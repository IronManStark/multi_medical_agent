"""质控规范知识库：条文查询、来源版本统计、RAG 语义检索。"""
from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.infra.mysql import SessionFactory
from app.models.regulation import QcRegulationRule
from app.rag.knowledge_base import SOURCE_LABELS
from app.rag.retriever import QcRuleRetriever
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

_retriever = QcRuleRetriever()


@router.get("/rules", response_model=ApiResponse)
async def list_rules(
    source: str | None = None,
    keyword: str | None = None,
    need_confirm: bool | None = None,
    include_inactive: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
) -> ApiResponse:
    async with SessionFactory() as session:
        stmt = select(QcRegulationRule)
        count_stmt = select(func.count()).select_from(QcRegulationRule)
        if not include_inactive:
            stmt = stmt.where(QcRegulationRule.active == True)  # noqa: E712
            count_stmt = count_stmt.where(QcRegulationRule.active == True)  # noqa: E712
        if source:
            stmt = stmt.where(QcRegulationRule.source == source)
            count_stmt = count_stmt.where(QcRegulationRule.source == source)
        if keyword:
            like = f"%{keyword}%"
            stmt = stmt.where(
                QcRegulationRule.title.like(like) | QcRegulationRule.content.like(like)
            )
            count_stmt = count_stmt.where(
                QcRegulationRule.title.like(like) | QcRegulationRule.content.like(like)
            )
        if need_confirm is not None:
            stmt = stmt.where(QcRegulationRule.need_confirm == need_confirm)
            count_stmt = count_stmt.where(QcRegulationRule.need_confirm == need_confirm)

        total = (await session.execute(count_stmt)).scalar_one()
        rows = (
            (
                await session.execute(
                    stmt.order_by(QcRegulationRule.source, QcRegulationRule.rule_code)
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        items = [
            {
                "id": r.id,
                "rule_code": r.rule_code,
                "source": r.source,
                "source_label": SOURCE_LABELS.get(r.source, r.source),
                "version": r.version,
                "chapter": r.chapter,
                "title": r.title,
                "content": r.content,
                "severity": r.severity,
                "score_weight": float(r.score_weight) if r.score_weight is not None else None,
                "check_dimension": r.check_dimension,
                "need_confirm": r.need_confirm,
                "active": r.active,
                "embedded": r.embedded,
            }
            for r in rows
        ]
    return ApiResponse.ok({"total": total, "page": page, "page_size": page_size, "items": items})


@router.get("/sources", response_model=ApiResponse)
async def rule_sources() -> ApiResponse:
    async with SessionFactory() as session:
        grouped = (
            await session.execute(
                select(
                    QcRegulationRule.source,
                    QcRegulationRule.version,
                    func.count(),
                )
                .where(QcRegulationRule.active == True)  # noqa: E712
                .group_by(QcRegulationRule.source, QcRegulationRule.version)
            )
        ).all()
    data: dict[str, dict] = {}
    for source, version, cnt in grouped:
        bucket = data.setdefault(
            source,
            {"source": source, "label": SOURCE_LABELS.get(source, source), "versions": []},
        )
        bucket["versions"].append({"version": version, "count": cnt})
    return ApiResponse.ok(list(data.values()))


@router.get("/search", response_model=ApiResponse)
async def semantic_search(
    q: str = Query(min_length=1, description="自然语言问题"),
    top_k: int = Query(default=5, ge=1, le=20),
) -> ApiResponse:
    hits = await _retriever.retrieve(q, top_k=top_k)
    return ApiResponse.ok({"query": q, "total": len(hits), "hits": hits})

"""质控引擎预置机器规则（db_quality_ctrl_test.qc_rule / Milvus qc_engine_rules）。

与 /knowledge（人工规范条文）分离：
- 列表/统计直接读 qc_rule MySQL 表（支持浏览、条件过滤）；
- 语义检索走 Milvus qc_engine_rules 向量集合。
"""
from fastapi import APIRouter, Query
from sqlalchemy import text

from app.infra.qc_mysql import QcSessionFactory
from app.llm.embedder import get_embedder
from app.rag.engine_rule_store import EngineRuleVectorStore
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/engine-rules", tags=["engine-rules"])
_store = EngineRuleVectorStore()

RULE_TYPE_LABELS = {
    1: "合规性",
    2: "及时性",
    3: "完整性",
    4: "相似性",
    5: "一致性",
    0: "其他",
    -1: "自定义",
}

_LIST_COLS = """
    rule_code, rule_name, rule_type, doc_type, use_case, category,
    hit_desc, `negative` AS negative, custom_flag, index_score,
    composite_score, version, definite_time, rule_nature,
    LEFT(rule_description, 600) AS rule_description
"""


@router.get("", response_model=ApiResponse)
async def list_engine_rules(
    keyword: str | None = None,
    rule_type: int | None = None,
    doc_type: str | None = None,
    negative: bool | None = None,
    custom_flag: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ApiResponse:
    where = ["rule_code IS NOT NULL", "rule_code <> ''"]
    params: dict = {}
    if rule_type is not None:
        where.append("rule_type = :rt")
        params["rt"] = rule_type
    if doc_type:
        where.append("doc_type = :dt")
        params["dt"] = doc_type
    if negative is not None:
        where.append("`negative` = :neg")
        params["neg"] = 1 if negative else 0
    if custom_flag is not None:
        where.append("custom_flag = :cf")
        params["cf"] = 1 if custom_flag else 0
    if keyword:
        where.append("(rule_name LIKE :kw OR hit_desc LIKE :kw OR rule_code LIKE :kw2 "
                     "OR rule_description LIKE :kw)")
        params["kw"] = f"%{keyword}%"
        params["kw2"] = f"%{keyword}%"
    where_sql = " WHERE " + " AND ".join(where)

    async with QcSessionFactory() as session:
        total = (
            await session.execute(text(f"SELECT COUNT(*) FROM qc_rule{where_sql}"), params)
        ).scalar_one()
        rows = (
            await session.execute(
                text(
                    f"SELECT {_LIST_COLS} FROM qc_rule{where_sql} "
                    "ORDER BY rule_type, rule_code LIMIT :limit OFFSET :offset"
                ),
                {**params, "limit": page_size, "offset": (page - 1) * page_size},
            )
        ).mappings().all()

    items = []
    for r in rows:
        d = dict(r)
        d["rule_type_label"] = RULE_TYPE_LABELS.get(d.get("rule_type"), "未知")
        d["negative"] = bool(d.get("negative"))
        d["custom_flag"] = bool(d.get("custom_flag"))
        items.append(d)
    return ApiResponse.ok({"total": total, "page": page, "page_size": page_size, "items": items})


@router.get("/stats", response_model=ApiResponse)
async def engine_rule_stats() -> ApiResponse:
    async with QcSessionFactory() as session:
        type_rows = (
            await session.execute(
                text("SELECT rule_type, COUNT(*) c FROM qc_rule "
                     "WHERE rule_code IS NOT NULL AND rule_code <> '' "
                     "GROUP BY rule_type ORDER BY c DESC")
            )
        ).all()
        neg = (
            await session.execute(
                text("SELECT COUNT(*) FROM qc_rule WHERE `negative`=1")
            )
        ).scalar_one()
        custom = (
            await session.execute(
                text("SELECT COUNT(*) FROM qc_rule WHERE custom_flag=1")
            )
        ).scalar_one()
        doc_rows = (
            await session.execute(
                text("SELECT doc_type, COUNT(*) c FROM qc_rule "
                     "WHERE doc_type IS NOT NULL AND doc_type<>'' "
                     "GROUP BY doc_type ORDER BY c DESC LIMIT 30")
            )
        ).all()
    return ApiResponse.ok(
        {
            "total": sum(r.c for r in type_rows),
            "by_type": [
                {"rule_type": r.rule_type,
                 "label": RULE_TYPE_LABELS.get(r.rule_type, "未知"),
                 "count": r.c}
                for r in type_rows
            ],
            "negative_count": neg,
            "custom_count": custom,
            "doc_types": [{"doc_type": r.doc_type, "count": r.c} for r in doc_rows],
            "milvus_entities": _store.count(),
        }
    )


@router.get("/search", response_model=ApiResponse)
async def engine_rule_semantic_search(
    q: str = Query(min_length=1, description="自然语言描述质控点/缺陷"),
    top_k: int = Query(default=5, ge=1, le=20),
    rule_type: int | None = Query(default=None, description="可选：按规则类型过滤"),
) -> ApiResponse:
    embedder = get_embedder()
    vector = await embedder.aembed_query(q)
    hits = _store.similarity_search(vector, top_k=top_k, rule_type=rule_type)
    for h in hits:
        h["rule_type_label"] = RULE_TYPE_LABELS.get(h.get("rule_type"), "未知")
        h["negative"] = bool(h.get("negative"))
    return ApiResponse.ok({"query": q, "total": len(hits), "hits": hits})

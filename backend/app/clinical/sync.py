"""疾病知识 → Milvus（clin_disease_kb）向量同步服务。

数据源：MySQL clin_disease（运营维护），一疾病一向量，主键 disease_code 幂等 upsert。
语义文本 = 名称/别名/科室 + 典型症状 + 简介 + 警示表现 + 检查方向。
"""
import asyncio
import logging
import time

from sqlalchemy import select

from app.infra.mysql import SessionFactory
from app.llm.embedder import embedding_ready, get_embedder
from app.models.clinical import ClinDisease
from app.rag.clinical_store import ClinDiseaseStore

logger = logging.getLogger(__name__)

EMBED_BATCH = 32

sync_state: dict = {
    "running": False, "total": 0, "done": 0,
    "started_at": None, "finished_at": None,
    "elapsed_seconds": None, "error": None,
}

_store = ClinDiseaseStore()


def get_sync_status() -> dict:
    return {**sync_state, "milvus_total": _store.count(), "embed_ready": embedding_ready()}


def build_semantic_text(d: ClinDisease, dept_name: str | None) -> str:
    parts = [f"疾病名称：{d.name}"]
    if d.aliases:
        parts.append(f"别名：{d.aliases}")
    if dept_name:
        parts.append(f"就诊科室：{dept_name}")
    if d.symptom_text:
        parts.append(f"典型症状：{d.symptom_text}")
    if d.intro:
        parts.append(f"疾病简介：{d.intro}")
    if d.red_flag_text:
        parts.append(f"警示表现：{d.red_flag_text}")
    if d.exam_text:
        parts.append(f"建议检查：{d.exam_text}")
    return "\n".join(parts)[:6000]


async def rebuild_disease_vectors() -> dict:
    if sync_state["running"]:
        return {"ok": False, "reason": "sync_already_running", **sync_state}
    if not embedding_ready():
        return {"ok": False, "reason": "embedder_not_ready"}

    sync_state.update(
        running=True, total=0, done=0, started_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        finished_at=None, elapsed_seconds=None, error=None,
    )
    started = time.monotonic()
    written = 0
    try:
        if not _store.ensure_collection():
            raise RuntimeError("Milvus clin_disease_kb 集合初始化失败")

        # 延迟导入避免循环依赖
        from app.clinical.knowledge import get_knowledge
        kb = await get_knowledge()

        async with SessionFactory() as session:
            diseases = list((await session.execute(
                select(ClinDisease).where(ClinDisease.active == True)  # noqa: E712
            )).scalars().all())

        sync_state["total"] = len(diseases)
        embedder = get_embedder()
        rows: list[dict] = []
        for d in diseases:
            dept_name = kb.dept_name(d.dept_code)
            rows.append({
                "disease_code": d.disease_code,
                "name": d.name,
                "aliases": d.aliases or "",
                "dept_code": d.dept_code,
                "dept_name": dept_name or "",
                "symptom_text": d.symptom_text or "",
                "semantic_text": build_semantic_text(d, dept_name),
            })

        for i in range(0, len(rows), EMBED_BATCH):
            chunk = rows[i : i + EMBED_BATCH]
            vectors = await embedder.embed_texts([r["semantic_text"] for r in chunk])
            written += _store.upsert_diseases(chunk, vectors)
            sync_state["done"] = min(i + EMBED_BATCH, len(rows))
            await asyncio.sleep(0)

        # 标记 MySQL embedded
        async with SessionFactory() as session:
            for d in diseases:
                d.embedded = True
            await session.commit()

        try:
            from pymilvus import Collection
            Collection(_store.collection_name).flush()
        except Exception:  # noqa: BLE001
            pass

        elapsed = round(time.monotonic() - started, 1)
        sync_state.update(
            running=False, finished_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            elapsed_seconds=elapsed,
        )
        logger.info("疾病向量同步完成：%s 条，用时 %ss", written, elapsed)
        return {"ok": True, "written": written, **get_sync_status()}
    except Exception as exc:  # noqa: BLE001
        logger.exception("疾病向量同步失败")
        sync_state.update(
            running=False, finished_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            elapsed_seconds=round(time.monotonic() - started, 1),
            error=f"{type(exc).__name__}: {exc}",
        )
        return {"ok": False, "error": sync_state["error"], **sync_state}

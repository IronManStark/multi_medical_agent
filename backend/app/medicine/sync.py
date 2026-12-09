import asyncio
import logging
import time

from app.llm.embedder import embedding_ready, get_embedder
from app.medicine.repository import MedicineLeafletRepository
from app.medicine.sections import build_semantic_text, has_answerable_content
from app.rag.medicine_store import MedicineSemanticStore

logger = logging.getLogger(__name__)

EMBED_BATCH = 64

sync_state: dict = {
    "running": False,
    "total": 0,
    "done": 0,
    "started_at": None,
    "finished_at": None,
    "elapsed_seconds": None,
    "error": None,
}

_repo = MedicineLeafletRepository()
_store = MedicineSemanticStore()


def get_sync_status() -> dict:
    return {
        **sync_state,
        "milvus_total": _store.count(),
        "embed_ready": embedding_ready(),
    }


def _to_store_row(profile: dict) -> dict | None:
    if not has_answerable_content(profile):
        return None
    sections = profile.get("sections", {})
    semantic_text = build_semantic_text(profile)
    if not semantic_text.strip():
        return None
    return {
        "entity_id": profile["entity_id"],
        "medicine": profile.get("medicine", ""),
        "trade_names": (sections.get("trade_names") or "")[:2048],
        "category": (sections.get("category_path") or sections.get("drug_type") or "")[:512],
        "semantic_text": semantic_text,
    }


async def rebuild_medicine_vectors() -> dict:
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
    skipped_skeletons: list[str] = []
    try:
        if not _store.ensure_collection():
            raise RuntimeError("Milvus medicine_kb 集合初始化失败（未启用或不可达）")

        total_medicines = await _repo.count_distinct_medicines()
        sync_state["total"] = total_medicines
        embedder = get_embedder()

        pending_rows: list[dict] = []

        async def flush() -> None:
            nonlocal written
            if not pending_rows:
                return
            texts = [r["semantic_text"] for r in pending_rows]
            vectors = await embedder.embed_texts(texts, batch_size=EMBED_BATCH)
            n = _store.upsert_medicines(pending_rows, vectors)
            written += n
            sync_state["done"] += len(pending_rows)
            pending_rows.clear()
            if sync_state["done"] % 2048 < EMBED_BATCH:
                logger.info(
                    "药品向量同步进度 %s/%s", sync_state["done"], sync_state["total"]
                )

        async for batch in _repo.iter_all_medicines():
            for profile in batch:
                row = _to_store_row(profile)
                if row is not None:
                    pending_rows.append(row)
                else:
                    skipped_skeletons.append(profile["entity_id"])
            if len(pending_rows) >= EMBED_BATCH:
                await flush()
                await asyncio.sleep(0)
        await flush()

        if skipped_skeletons:
            deleted = 0
            for i in range(0, len(skipped_skeletons), 500):
                deleted += _store.delete_by_ids(skipped_skeletons[i : i + 500])
            logger.info("已清理类目骨架向量 %s 条", deleted)

        try:
            from pymilvus import Collection

            Collection(_store.collection_name).flush()
        except Exception:  # noqa: BLE001
            pass

        elapsed = round(time.monotonic() - started, 1)
        sync_state.update(
            running=False,
            finished_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            elapsed_seconds=elapsed,
        )
        logger.info("药品向量同步完成：%s 个实体，写入 %s 条，跳过骨架 %s 条，用时 %ss",
                    sync_state["done"], written, len(skipped_skeletons), elapsed)
        return {"ok": True, "written": written,
                "skipped_skeletons": len(skipped_skeletons), **get_sync_status()}
    except Exception as exc:  # noqa: BLE001
        logger.exception("药品向量同步失败")
        sync_state.update(
            running=False,
            finished_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            elapsed_seconds=round(time.monotonic() - started, 1),
            error=f"{type(exc).__name__}: {exc}",
        )
        return {"ok": False, "error": sync_state["error"], **sync_state}

"""药品知识库 → Milvus 向量同步服务。

策略：「一药一向量」。kg_medicine_detail 约 3.1 万药品 / 106 万属性行，
鉴别、检查、含量测定等药学检验段不进入语义文本（患者咨询不查、只增噪声），
每药仅拼装名称/别名/分类/简介/适应病症/用法要点。

特性：
- 幂等：主键 entity_id upsert，可随时全量重跑，不产生重复；
- 批处理：分页扫描 + 分批嵌入/写入，内存与 MySQL 负载平稳；
- 可观测：进程内同步状态（供 /medicine-kb/status 查询，API 触发时可见进度）。
"""
import asyncio
import logging
import time

from app.llm.embedder import embedding_ready, get_embedder
from app.medicine.repository import MedicineLeafletRepository
from app.medicine.sections import build_semantic_text, has_answerable_content
from app.rag.medicine_store import MedicineSemanticStore

logger = logging.getLogger(__name__)

EMBED_BATCH = 64

# 进程内同步状态（单实例部署足够；重启后回到 idle）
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
    # 类目骨架实体（仅名称/分类，无任何可答正文）不入向量库，避免疾病检索被其名称强匹配占位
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
    """全量重建药品向量（幂等）。并发触发时直接拒绝，避免重入。"""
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
                # 让出事件循环，API 触发时状态查询/心跳不被饿死
                await asyncio.sleep(0)
        await flush()

        # 清理历史同步写入的骨架向量（首次全量同步曾纳入 2.6 万类目节点）
        if skipped_skeletons:
            deleted = 0
            for i in range(0, len(skipped_skeletons), 500):
                deleted += _store.delete_by_ids(skipped_skeletons[i : i + 500])
            logger.info("已清理类目骨架向量 %s 条", deleted)

        # flush 后 num_entities 统计才准确（upsert/delete 未 flush 时计数不准）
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

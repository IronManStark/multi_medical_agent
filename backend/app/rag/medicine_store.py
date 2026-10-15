"""药品知识向量集合（medicine_kb）封装。

与 qc_rules / qc_engine_rules 物理隔离的独立集合：
- 粒度为「一药一向量」（约 3.1 万条），语义文本含名称/别名/分类/简介/适应病症/用法要点；
- 用途：疾病/症状 → 用药的语义召回，以及药名口语化、错别字兜底；
- 主键 entity_id，幂等 upsert，药品知识更新后可直接重跑同步不产生重复。

Milvus 不可用时所有方法安全降级返回空/0，不阻断对话主链路。
"""
import logging

from pymilvus import (
    Collection,
    CollectionSchema,
    DataType,
    FieldSchema,
    utility,
)

from app.core.config import settings
from app.infra.milvus import ALIAS, connect_milvus

logger = logging.getLogger(__name__)


class MedicineSemanticStore:
    def __init__(self, collection_name: str | None = None, dim: int | None = None) -> None:
        self.collection_name = collection_name or settings.milvus_collection_medicine
        self.dim = dim or settings.milvus_vector_dim

    def ensure_collection(self) -> bool:
        if not connect_milvus():
            return False
        try:
            if utility.has_collection(self.collection_name, using=ALIAS):
                return True
            schema = CollectionSchema(
                fields=[
                    FieldSchema(name="entity_id", dtype=DataType.VARCHAR,
                                max_length=64, is_primary=True),
                    FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR,
                                dim=self.dim),
                    FieldSchema(name="medicine", dtype=DataType.VARCHAR, max_length=128),
                    FieldSchema(name="trade_names", dtype=DataType.VARCHAR, max_length=2048),
                    FieldSchema(name="category", dtype=DataType.VARCHAR, max_length=512),
                    FieldSchema(name="semantic_text", dtype=DataType.VARCHAR,
                                max_length=65535),
                ],
                description="药品说明书语义库（一药一向量，bge-zh-512）",
            )
            collection = Collection(self.collection_name, schema=schema, using=ALIAS)
            collection.create_index(
                "embedding",
                {"index_type": "AUTOINDEX", "metric_type": "COSINE", "params": {}},
            )
            logger.info("已创建 Milvus 药品集合: %s", self.collection_name)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("药品集合初始化失败: %s", exc)
            return False

    def upsert_medicines(self, rows: list[dict], embeddings: list[list[float]]) -> int:
        """rows 字段：entity_id/medicine/trade_names/category/semantic_text。"""
        if not self.ensure_collection():
            return 0
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            collection.upsert(
                [
                    [r["entity_id"] for r in rows],
                    embeddings,
                    [r["medicine"][:128] for r in rows],
                    [(r.get("trade_names") or "")[:2048] for r in rows],
                    [(r.get("category") or "")[:512] for r in rows],
                    [r["semantic_text"][:65535] for r in rows],
                ]
            )
            collection.load()
            return len(rows)
        except Exception as exc:  # noqa: BLE001
            logger.warning("药品向量写入失败: %s", exc)
            return 0

    def semantic_search(
        self, query_embedding: list[float], top_k: int = 8, score_floor: float = 0.35
    ) -> list[dict]:
        """语义召回药品实体。score_floor 过滤低相关（COSINE 归一化后取值 0~1）。"""
        if not self.ensure_collection():
            return []
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            collection.load()
            hits = collection.search(
                data=[query_embedding],
                anns_field="embedding",
                param={"metric_type": "COSINE"},
                limit=top_k,
                output_fields=["entity_id", "medicine", "trade_names", "category"],
            )[0]
            results = []
            for hit in hits:
                score = float(hit.distance)
                if score < score_floor:
                    continue
                entity = hit.entity
                results.append(
                    {
                        "entity_id": entity.get("entity_id"),
                        "medicine": entity.get("medicine"),
                        "trade_names": entity.get("trade_names") or "",
                        "category": entity.get("category") or "",
                        "score": score,
                    }
                )
            return results
        except Exception as exc:  # noqa: BLE001
            logger.warning("药品语义检索失败: %s", exc)
            return []

    def count(self) -> int:
        if not self.ensure_collection():
            return 0
        try:
            return Collection(self.collection_name, using=ALIAS).num_entities
        except Exception as exc:  # noqa: BLE001
            logger.warning("药品集合计数失败: %s", exc)
            return 0

    def delete_by_ids(self, entity_ids: list[str]) -> int:
        """按主键删除向量（重建时清理无正文的类目骨架实体）。"""
        if not entity_ids or not self.ensure_collection():
            return 0
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            quoted = ",".join(f'"{eid}"' for eid in entity_ids)
            collection.delete(f"entity_id in [{quoted}]")
            return len(entity_ids)
        except Exception as exc:  # noqa: BLE001
            logger.warning("药品向量删除失败: %s", exc)
            return 0

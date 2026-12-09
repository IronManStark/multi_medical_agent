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

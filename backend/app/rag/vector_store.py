"""Milvus 向量集合封装（质控规范规则）。

Milvus 暂缓部署期间：连接失败/未启用时所有方法安全降级，
不向上抛出，保证主流程可运行。
"""
import logging

from pymilvus import (
    Collection,
    CollectionSchema,
    DataType,
    FieldSchema,
    connections,
    utility,
)

from app.core.config import settings
from app.infra.milvus import ALIAS, connect_milvus

logger = logging.getLogger(__name__)


class QcRuleVectorStore:
    """qc_rules 集合：规范条文 + 向量 + 来源/版本元数据。"""

    def __init__(self, collection_name: str | None = None, dim: int | None = None) -> None:
        self.collection_name = collection_name or settings.milvus_collection_qc_rules
        self.dim = dim or settings.milvus_vector_dim

    def _ready(self) -> bool:
        return connect_milvus()

    def ensure_collection(self) -> bool:
        if not self._ready():
            return False
        try:
            if utility.has_collection(self.collection_name, using=ALIAS):
                return True
            schema = CollectionSchema(
                fields=[
                    FieldSchema(name="rule_id", dtype=DataType.VARCHAR, is_primary=True, max_length=128),
                    FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=self.dim),
                    FieldSchema(name="source", dtype=DataType.VARCHAR, max_length=64),
                    FieldSchema(name="version", dtype=DataType.VARCHAR, max_length=32),
                    FieldSchema(name="title", dtype=DataType.VARCHAR, max_length=512),
                    FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=65535),
                ],
                description="病历质控规范向量库（版本化）",
            )
            collection = Collection(self.collection_name, schema=schema, using=ALIAS)
            collection.create_index(
                "embedding",
                {
                    "index_type": "AUTOINDEX",
                    "metric_type": "COSINE",
                    "params": {},
                },
            )
            logger.info("已创建 Milvus 集合: %s", self.collection_name)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("创建 Milvus 集合失败: %s", exc)
            return False

    def similarity_search(self, query_embedding: list[float], top_k: int = 5) -> list[dict]:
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
                output_fields=["rule_id", "source", "version", "title", "content"],
            )
            results: list[dict] = []
            for hit in hits[0]:
                entity = hit.entity
                results.append(
                    {
                        "rule_id": entity.get("rule_id"),
                        "source": entity.get("source"),
                        "version": entity.get("version"),
                        "title": entity.get("title"),
                        "content": entity.get("content"),
                        "score": float(hit.distance),
                    }
                )
            return results
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus 检索失败: %s", exc)
            return []

    def upsert_rules(self, rows: list[dict], embeddings: list[list[float]]) -> int:
        """rows 字段: rule_id/source/version/title/content。"""
        if not self.ensure_collection():
            return 0
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            data = [
                [r["rule_id"] for r in rows],
                embeddings,
                [r["source"] for r in rows],
                [r["version"] for r in rows],
                [r["title"] for r in rows],
                [r["content"] for r in rows],
            ]
            collection.upsert(data)
            collection.load()
            logger.info("Milvus upsert %s 条规则", len(rows))
            return len(rows)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus 写入失败: %s", exc)
            return 0

    def delete_by_ids(self, rule_ids: list[str]) -> int:
        """按主键 rule_id 删除向量。"""
        if not rule_ids or not utility.has_collection(self.collection_name, using=ALIAS):
            return 0
        collection = Collection(self.collection_name, using=ALIAS)
        quoted = ",".join(f'"{rid}"' for rid in rule_ids)
        collection.delete(f"rule_id in [{quoted}]")
        collection.load()
        return len(rule_ids)

"""机器质控规则向量集合（qc_engine_rules）封装。

与规范条文集合 qc_rules 分离：
- qc_rules：人工规范条文（病历书写基本规范/浙江评分表），供"引用依据"；
- qc_engine_rules：质控引擎预置的机器可执行规则（前提条件+命中条件），
  供"按语义召回适用的判定规则/规则编码"。

向量：bge-small-zh-v1.5，512 维，COSINE。
主键 rule_code（幂等 upsert）。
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

COLLECTION = "qc_engine_rules"


class EngineRuleVectorStore:
    def __init__(self, collection_name: str | None = None, dim: int | None = None):
        self.collection_name = collection_name or COLLECTION
        self.dim = dim or settings.milvus_vector_dim

    def ensure_collection(self) -> bool:
        if not connect_milvus():
            return False
        try:
            if utility.has_collection(self.collection_name, using=ALIAS):
                return True
            schema = CollectionSchema(
                fields=[
                    FieldSchema(name="rule_code", dtype=DataType.VARCHAR, max_length=128,
                                is_primary=True),
                    FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=self.dim),
                    FieldSchema(name="rule_name", dtype=DataType.VARCHAR, max_length=512),
                    FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=65535),
                    FieldSchema(name="hit_desc", dtype=DataType.VARCHAR, max_length=4096),
                    FieldSchema(name="doc_type", dtype=DataType.VARCHAR, max_length=64),
                    FieldSchema(name="rule_type", dtype=DataType.INT16),
                    FieldSchema(name="category", dtype=DataType.INT16),
                    FieldSchema(name="use_case", dtype=DataType.INT16),
                    FieldSchema(name="negative", dtype=DataType.INT8),
                    FieldSchema(name="custom_flag", dtype=DataType.INT8),
                    FieldSchema(name="index_score", dtype=DataType.FLOAT),
                    FieldSchema(name="composite_score", dtype=DataType.FLOAT),
                    FieldSchema(name="version", dtype=DataType.VARCHAR, max_length=64),
                ],
                description="质控引擎预置机器规则向量(bge-zh-512)",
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
            logger.info("Milvus 机器规则集合已创建: %s", self.collection_name)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("机器规则集合初始化失败: %s", exc)
            return False

    def upsert_rules(self, rows: list[dict], embeddings: list[list[float]]) -> int:
        if not self.ensure_collection():
            return 0
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            data = [
                [r["rule_code"] for r in rows],
                embeddings,
                [r["rule_name"] for r in rows],
                [r["content"] for r in rows],
                [r["hit_desc"] for r in rows],
                [r["doc_type"] for r in rows],
                [r["rule_type"] for r in rows],
                [r["category"] for r in rows],
                [r["use_case"] for r in rows],
                [r["negative"] for r in rows],
                [r["custom_flag"] for r in rows],
                [r["index_score"] for r in rows],
                [r["composite_score"] for r in rows],
                [r["version"] for r in rows],
            ]
            collection.upsert(data)
            collection.load()
            logger.info("Milvus upsert %s 条机器规则", len(rows))
            return len(rows)
        except Exception as exc:  # noqa: BLE001
            logger.warning("机器规则写入失败: %s", exc)
            return 0

    def similarity_search(self, query_embedding: list[float], top_k: int = 5,
                          rule_type: int | None = None) -> list[dict]:
        if not self.ensure_collection():
            return []
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            collection.load()
            expr = f"rule_type == {rule_type}" if rule_type is not None else None
            hits = collection.search(
                data=[query_embedding],
                anns_field="embedding",
                param={"metric_type": "COSINE"},
                limit=top_k,
                expr=expr,
                output_fields=[
                    "rule_code", "rule_name", "content", "hit_desc", "doc_type",
                    "rule_type", "category", "use_case", "negative",
                    "index_score", "composite_score", "version",
                ],
            )[0]
            return [
                {
                    "rule_code": hit.entity.get("rule_code"),
                    "rule_name": hit.entity.get("rule_name"),
                    "content": hit.entity.get("content"),
                    "hit_desc": hit.entity.get("hit_desc"),
                    "doc_type": hit.entity.get("doc_type"),
                    "rule_type": hit.entity.get("rule_type"),
                    "category": hit.entity.get("category"),
                    "use_case": hit.entity.get("use_case"),
                    "negative": hit.entity.get("negative"),
                    "index_score": hit.entity.get("index_score"),
                    "composite_score": hit.entity.get("composite_score"),
                    "version": hit.entity.get("version"),
                    "score": float(hit.distance),
                }
                for hit in hits
            ]
        except Exception as exc:  # noqa: BLE001
            logger.warning("机器规则检索失败: %s", exc)
            return []

    def count(self) -> int:
        if not self.ensure_collection():
            return 0
        try:
            return Collection(self.collection_name, using=ALIAS).num_entities
        except Exception:  # noqa: BLE001
            return 0

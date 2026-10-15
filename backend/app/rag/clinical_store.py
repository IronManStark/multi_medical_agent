"""智能问诊 RAG 向量集合封装。

- ClinDiseaseStore：clin_disease_kb，一疾病一向量（数据源 MySQL clin_disease），
  用于"症状群 → 可能疾病"的语义召回，主键 disease_code 幂等 upsert；
- ClinGuidelineStore：clin_guideline_kb，诊疗指南/健康科普文档块，
  主键 chunk_id（来源文件+章节+内容 hash），重复导入自动去重。

Milvus 不可用时全部方法安全降级，不阻断问诊主链路。
"""
import logging

from pymilvus import Collection, CollectionSchema, DataType, FieldSchema, utility

from app.core.config import settings
from app.infra.milvus import ALIAS, connect_milvus

logger = logging.getLogger(__name__)


class ClinDiseaseStore:
    def __init__(self, collection_name: str | None = None, dim: int | None = None) -> None:
        self.collection_name = collection_name or settings.milvus_collection_clin_disease
        self.dim = dim or settings.milvus_vector_dim

    def ensure_collection(self) -> bool:
        if not connect_milvus():
            return False
        try:
            if utility.has_collection(self.collection_name, using=ALIAS):
                return True
            schema = CollectionSchema(
                fields=[
                    FieldSchema(name="disease_code", dtype=DataType.VARCHAR,
                                max_length=64, is_primary=True),
                    FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=self.dim),
                    FieldSchema(name="name", dtype=DataType.VARCHAR, max_length=128),
                    FieldSchema(name="aliases", dtype=DataType.VARCHAR, max_length=512),
                    FieldSchema(name="dept_code", dtype=DataType.VARCHAR, max_length=32),
                    FieldSchema(name="dept_name", dtype=DataType.VARCHAR, max_length=64),
                    FieldSchema(name="symptom_text", dtype=DataType.VARCHAR, max_length=4096),
                    FieldSchema(name="semantic_text", dtype=DataType.VARCHAR, max_length=16384),
                ],
                description="智能问诊疾病画像向量库（bge-zh-512）",
            )
            collection = Collection(self.collection_name, schema=schema, using=ALIAS)
            collection.create_index(
                "embedding",
                {"index_type": "AUTOINDEX", "metric_type": "COSINE", "params": {}},
            )
            logger.info("已创建 Milvus 疾病集合: %s", self.collection_name)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("疾病集合初始化失败: %s", exc)
            return False

    def upsert_diseases(self, rows: list[dict], embeddings: list[list[float]]) -> int:
        if not self.ensure_collection():
            return 0
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            collection.upsert([
                [r["disease_code"] for r in rows],
                embeddings,
                [r["name"][:128] for r in rows],
                [(r.get("aliases") or "")[:512] for r in rows],
                [(r.get("dept_code") or "")[:32] for r in rows],
                [(r.get("dept_name") or "")[:64] for r in rows],
                [(r.get("symptom_text") or "")[:4096] for r in rows],
                [r["semantic_text"][:16384] for r in rows],
            ])
            collection.load()
            return len(rows)
        except Exception as exc:  # noqa: BLE001
            logger.warning("疾病向量写入失败: %s", exc)
            return 0

    def search(self, query_embedding: list[float], top_k: int = 6,
               score_floor: float = 0.45) -> list[dict]:
        if not self.ensure_collection():
            return []
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            collection.load()
            hits = collection.search(
                data=[query_embedding], anns_field="embedding",
                param={"metric_type": "COSINE"}, limit=top_k,
                output_fields=["disease_code", "name", "aliases", "dept_code",
                               "dept_name", "symptom_text"],
            )[0]
            out = []
            for hit in hits:
                score = float(hit.distance)
                if score < score_floor:
                    continue
                e = hit.entity
                out.append({
                    "disease_code": e.get("disease_code"),
                    "name": e.get("name"),
                    "aliases": e.get("aliases") or "",
                    "dept_code": e.get("dept_code") or "",
                    "dept_name": e.get("dept_name") or "",
                    "symptom_text": e.get("symptom_text") or "",
                    "score": score,
                })
            return out
        except Exception as exc:  # noqa: BLE001
            logger.warning("疾病语义检索失败: %s", exc)
            return []

    def count(self) -> int:
        if not self.ensure_collection():
            return 0
        try:
            return Collection(self.collection_name, using=ALIAS).num_entities
        except Exception as exc:  # noqa: BLE001
            logger.warning("疾病集合计数失败: %s", exc)
            return 0


class ClinGuidelineStore:
    """诊疗指南/科普文档块集合（chunk 级，内容 hash 主键）。"""

    def __init__(self, collection_name: str | None = None, dim: int | None = None) -> None:
        self.collection_name = collection_name or settings.milvus_collection_clin_guideline
        self.dim = dim or settings.milvus_vector_dim

    def ensure_collection(self) -> bool:
        if not connect_milvus():
            return False
        try:
            if utility.has_collection(self.collection_name, using=ALIAS):
                return True
            schema = CollectionSchema(
                fields=[
                    FieldSchema(name="chunk_id", dtype=DataType.VARCHAR,
                                max_length=64, is_primary=True),
                    FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=self.dim),
                    FieldSchema(name="source", dtype=DataType.VARCHAR, max_length=256),
                    FieldSchema(name="title", dtype=DataType.VARCHAR, max_length=256),
                    FieldSchema(name="section", dtype=DataType.VARCHAR, max_length=256),
                    FieldSchema(name="version", dtype=DataType.VARCHAR, max_length=64),
                    FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=16384),
                ],
                description="智能问诊诊疗指南/科普文档块（bge-zh-512）",
            )
            collection = Collection(self.collection_name, schema=schema, using=ALIAS)
            collection.create_index(
                "embedding",
                {"index_type": "AUTOINDEX", "metric_type": "COSINE", "params": {}},
            )
            logger.info("已创建 Milvus 指南集合: %s", self.collection_name)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("指南集合初始化失败: %s", exc)
            return False

    def upsert_chunks(self, rows: list[dict], embeddings: list[list[float]]) -> int:
        if not self.ensure_collection():
            return 0
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            collection.upsert([
                [r["chunk_id"] for r in rows],
                embeddings,
                [(r.get("source") or "")[:256] for r in rows],
                [(r.get("title") or "")[:256] for r in rows],
                [(r.get("section") or "")[:256] for r in rows],
                [(r.get("version") or "")[:64] for r in rows],
                [r["content"][:16384] for r in rows],
            ])
            collection.load()
            return len(rows)
        except Exception as exc:  # noqa: BLE001
            logger.warning("指南向量写入失败: %s", exc)
            return 0

    def delete_by_source(self, source: str) -> int:
        """按来源文件删除其全部块（文档重新导入前清理旧版本）。"""
        if not source or not self.ensure_collection():
            return 0
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            collection.delete(f'source == "{source}"')
            return 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("指南向量删除失败: %s", exc)
            return 0

    def search(self, query_embedding: list[float], top_k: int = 4,
               score_floor: float = 0.4) -> list[dict]:
        if not self.ensure_collection():
            return []
        try:
            collection = Collection(self.collection_name, using=ALIAS)
            collection.load()
            hits = collection.search(
                data=[query_embedding], anns_field="embedding",
                param={"metric_type": "COSINE"}, limit=top_k,
                output_fields=["chunk_id", "source", "title", "section",
                               "version", "content"],
            )[0]
            out = []
            for hit in hits:
                score = float(hit.distance)
                if score < score_floor:
                    continue
                e = hit.entity
                out.append({
                    "chunk_id": e.get("chunk_id"),
                    "source": e.get("source") or "",
                    "title": e.get("title") or "",
                    "section": e.get("section") or "",
                    "version": e.get("version") or "",
                    "content": e.get("content") or "",
                    "score": score,
                })
            return out
        except Exception as exc:  # noqa: BLE001
            logger.warning("指南语义检索失败: %s", exc)
            return []

    def count(self) -> int:
        if not self.ensure_collection():
            return 0
        try:
            return Collection(self.collection_name, using=ALIAS).num_entities
        except Exception as exc:  # noqa: BLE001
            logger.warning("指南集合计数失败: %s", exc)
            return 0

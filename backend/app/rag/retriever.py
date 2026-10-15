"""RAG 检索器：把用户问题向量化后从质控规范库召回相关条文。"""
import logging

from app.llm.embedder import embedding_ready, get_embedder
from app.rag.vector_store import QcRuleVectorStore

logger = logging.getLogger(__name__)


class QcRuleRetriever:
    def __init__(self) -> None:
        self.store = QcRuleVectorStore()

    async def retrieve(self, query: str, top_k: int = 5) -> list[dict]:
        if not embedding_ready():
            logger.info("Embedding 未就绪，RAG 检索返回空（降级）")
            return []
        try:
            vector = await get_embedder().aembed_query(query)
        except Exception as exc:  # noqa: BLE001
            logger.warning("向量化失败，RAG 降级: %s", exc)
            return []
        return self.store.similarity_search(vector, top_k=top_k)

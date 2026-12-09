import asyncio
import logging
import os
from typing import Any

from app.core.config import settings

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

def _model_is_cached(repo_id: str) -> bool:
    cache_root = os.path.expanduser(
        os.environ.get("HF_HOME")
        or os.path.expanduser("~/.cache/huggingface")
    )
    repo_dir = os.path.join(cache_root, "hub", f"models--{repo_id.replace('/', '--')}", "snapshots")
    if not os.path.isdir(repo_dir):
        return False
    for snap in os.listdir(repo_dir):
        if os.path.isfile(os.path.join(repo_dir, snap, "config.json")):
            return True
    return False


if _model_is_cached(settings.embedding_local_model):
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

logger = logging.getLogger(__name__)


class LocalBgeEmbedder:
    def __init__(self) -> None:
        self._model = None
        self.dim = settings.milvus_vector_dim

    def _ensure_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("加载本地 embedding 模型: %s", settings.embedding_local_model)
            self._model = SentenceTransformer(
                settings.embedding_local_model,
                device="cpu",
                prompts={},
            )
        return self._model

    @staticmethod
    def _encode_sync(model: Any, texts: list[str], batch_size: int = 64) -> list[list[float]]:
        vectors = model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        return [v.astype(float).tolist() for v in vectors]

    async def aembed_query(self, text: str) -> list[float]:
        vectors = await self.embed_texts([text])
        return vectors[0]

    async def embed_texts(self, texts: list[str], batch_size: int = 64) -> list[list[float]]:
        if not texts:
            return []
        model = self._ensure_model()
        return await asyncio.to_thread(self._encode_sync, model, texts, batch_size)


class OpenAICompatEmbedder:
    def __init__(self) -> None:
        from langchain_openai import OpenAIEmbeddings

        self._impl = OpenAIEmbeddings(
            model=settings.embedding_model,
            openai_api_base=settings.embedding_base_url,
            openai_api_key=settings.embedding_api_key,
        )
        self.dim = settings.milvus_vector_dim

    async def aembed_query(self, text: str) -> list[float]:
        return await self._impl.aembed_query(text)

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await self._impl.aembed_documents(texts)


_embedder: LocalBgeEmbedder | OpenAICompatEmbedder | None = None


def get_embedder():
    global _embedder
    if _embedder is None:
        if settings.embedding_provider == "openai" and settings.embedding_api_key:
            _embedder = OpenAICompatEmbedder()
        else:
            _embedder = LocalBgeEmbedder()
    return _embedder


def embedding_ready() -> bool:
    if settings.embedding_provider == "openai":
        return bool(settings.embedding_api_key)
    return True

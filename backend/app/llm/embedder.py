"""Embedding 统一封装。

- provider=local：本地中文模型 BAAI/bge-small-zh-v1.5（512 维，无需外部 API），
  推理在线程池中执行，不阻塞事件循环；模型首次使用时从镜像站下载。
- provider=openai：走 OpenAI 兼容 embedding 端点（将来可切私有化 Qwen embedding）。
"""
import asyncio
import logging
import os
from typing import Any

from app.core.config import settings

# 模型下载走国内镜像（必须在 huggingface_hub 被导入前设置）
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
# hf-xet 与镜像站兼容性差，易出现无 CPU/无连接的假死，统一禁用走普通 HTTPS 下载
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

# 模型已在本地缓存时强制离线：避免 sentence-transformers 每次启动联网检查更新，
# 在内网/代理不稳时长时间重试导致服务卡死（首次部署需先在可联网环境完成一次模型下载）。
# 直接检测 HF 缓存目录（try_to_load_from_cache 对 snapshot 结构可能误判为未缓存）。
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
    """本地 bge 中文向量模型（单例懒加载）。"""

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
                prompts={},  # bge v1.5 检索短文本无需指令前缀
            )
        return self._model

    @staticmethod
    def _encode_sync(model: Any, texts: list[str], batch_size: int = 64) -> list[list[float]]:
        vectors = model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,  # 归一化后与 Milvus COSINE 口径一致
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
    """OpenAI 兼容端点 embedding（备用：私有化 Qwen 提供 embedding 时切换）。"""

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
    """按配置返回 embedding 单例。"""
    global _embedder
    if _embedder is None:
        if settings.embedding_provider == "openai" and settings.embedding_api_key:
            _embedder = OpenAICompatEmbedder()
        else:
            _embedder = LocalBgeEmbedder()
    return _embedder


def embedding_ready() -> bool:
    """openai 模式必须有 key；local 模式始终可用（首次调用时下载模型）。"""
    if settings.embedding_provider == "openai":
        return bool(settings.embedding_api_key)
    return True

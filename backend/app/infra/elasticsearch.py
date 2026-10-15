"""Elasticsearch 异步客户端（文书详情正文存储，服务端 8.5.x）。"""
from elasticsearch import AsyncElasticsearch

from app.core.config import settings

es_client: AsyncElasticsearch = AsyncElasticsearch(
    hosts=settings.es_host_list,
    basic_auth=(settings.es_user, settings.es_password),
    verify_certs=settings.es_verify_certs,
    request_timeout=8,
)


async def ping_es() -> dict:
    try:
        info = await es_client.info()
        return {
            "status": "ok",
            "version": info["version"]["number"],
            "cluster": info.get("cluster_name"),
        }
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}


async def close_es() -> None:
    await es_client.close()

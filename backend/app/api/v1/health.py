"""基础设施健康检查：MySQL / Elasticsearch / Redis / Milvus / LLM。"""
import asyncio

from fastapi import APIRouter

from app.core.config import settings
from app.infra.elasticsearch import ping_es
from app.infra.his_mysql import ping_his
from app.infra.kb_mysql import ping_kb
from app.infra.milvus import ping_milvus
from app.infra.mysql import ping_mysql
from app.infra.redis import ping_redis
from app.llm.factory import list_available_models
from app.schemas.common import ApiResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=ApiResponse)
async def health_check() -> ApiResponse:
    mysql_res, es_res, redis_res, milvus_res, his_res, kb_res = await asyncio.gather(
        ping_mysql(), ping_es(), ping_redis(), ping_milvus(), ping_his(), ping_kb()
    )

    endpoints = list_available_models()
    llm_status = {
        "status": "ok" if any(m["configured"] for m in endpoints) else "skipped",
        "default_model": settings.llm_default_model,
        "models": endpoints,
        "detail": None
        if any(m["configured"] for m in endpoints)
        else "未配置 api_key，Agent 运行于降级模式",
    }

    data = {
        "app": settings.app_name,
        "components": {
            "mysql": mysql_res,
            "his_mysql": his_res,
            "knowledge_mysql": kb_res,
            "elasticsearch": es_res,
            "redis": redis_res,
            "milvus": milvus_res,
            "llm": llm_status,
        },
    }
    return ApiResponse.ok(data)

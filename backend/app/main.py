"""FastAPI 应用入口。"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# 导入 agents / tools 包以触发注册（必须在路由使用前）
import app.agents  # noqa: F401
import app.tools  # noqa: F401
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.infra.elasticsearch import close_es
from app.infra.his_mysql import close_his
from app.infra.kb_mysql import close_kb
from app.infra.milvus import disconnect_milvus
from app.infra.mysql import close_mysql
from app.infra.redis import close_redis

setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("启动 %s", settings.app_name)
    yield
    logger.info("关闭连接 ...")
    await close_mysql()
    await close_his()
    await close_kb()
    await close_es()
    await close_redis()
    disconnect_milvus()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/", tags=["root"])
async def root() -> dict:
    return {"app": settings.app_name, "docs": "/docs", "health": "/api/v1/health"}

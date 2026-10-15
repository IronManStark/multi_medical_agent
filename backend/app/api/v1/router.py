"""v1 路由聚合。"""
from fastapi import APIRouter

from app.api.v1 import (
    chat,
    consult_kb,
    engine_rules,
    health,
    his,
    knowledge,
    medicine_kb,
    meta,
    physical_reports,
    reports,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(meta.router)
api_router.include_router(chat.router)
api_router.include_router(knowledge.router)
api_router.include_router(his.router)
api_router.include_router(reports.router)
api_router.include_router(engine_rules.router)
api_router.include_router(medicine_kb.router)
api_router.include_router(consult_kb.router)
api_router.include_router(physical_reports.router)

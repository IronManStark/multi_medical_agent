"""v1 路由聚合。"""
from fastapi import APIRouter, Depends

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
from app.api.v1.auth import auth_router, user_router
from app.security.deps import get_current_admin, get_current_user, require_permission

api_router = APIRouter(prefix="/api/v1")

# 登录 / 当前用户 / 菜单清单（login 公开，其余接口内部自控）
api_router.include_router(auth_router)
# 人员管理（仅管理员）
api_router.include_router(user_router, dependencies=[Depends(get_current_admin)])

# 业务接口：按菜单权限码做接口级鉴权
api_router.include_router(health.router, dependencies=[Depends(require_permission("health"))])
api_router.include_router(meta.router, dependencies=[Depends(get_current_user)])
api_router.include_router(chat.router, dependencies=[Depends(require_permission("chat"))])
api_router.include_router(knowledge.router, dependencies=[Depends(require_permission("knowledge"))])
api_router.include_router(his.router, dependencies=[Depends(require_permission("agent_record_qc"))])
api_router.include_router(reports.router, dependencies=[Depends(require_permission("reports"))])
api_router.include_router(engine_rules.router, dependencies=[Depends(require_permission("health"))])
api_router.include_router(medicine_kb.router, dependencies=[Depends(require_permission("health"))])
api_router.include_router(consult_kb.router, dependencies=[Depends(require_permission("health"))])
api_router.include_router(
    physical_reports.router, dependencies=[Depends(require_permission("agent_physical_report"))]
)

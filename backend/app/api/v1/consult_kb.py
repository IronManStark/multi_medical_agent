"""智能问诊诊疗知识库：覆盖情况查询与疾病向量后台同步。"""
import asyncio

from fastapi import APIRouter
from sqlalchemy import func, select

from app.clinical.knowledge import get_knowledge, reset_cache
from app.clinical.sync import get_sync_status, rebuild_disease_vectors
from app.infra.mysql import SessionFactory
from app.models.clinical import (
    ClinDepartment,
    ClinDisease,
    ClinInterviewTemplate,
    ClinRedFlag,
    ClinSymptomRoute,
)
from app.rag.clinical_store import ClinDiseaseStore, ClinGuidelineStore
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/consult-kb", tags=["consult-kb"])

_disease_store = ClinDiseaseStore()
_guideline_store = ClinGuidelineStore()


@router.get("/status", response_model=ApiResponse)
async def consult_kb_status() -> ApiResponse:
    """MySQL 运营表行数 + Milvus 向量集合覆盖 + 同步进度。"""
    async with SessionFactory() as session:
        counts = {
            "departments": (await session.execute(
                select(func.count()).select_from(ClinDepartment)
            )).scalar_one(),
            "red_flags": (await session.execute(
                select(func.count()).select_from(ClinRedFlag)
            )).scalar_one(),
            "symptom_routes": (await session.execute(
                select(func.count()).select_from(ClinSymptomRoute)
            )).scalar_one(),
            "templates": (await session.execute(
                select(func.count()).select_from(ClinInterviewTemplate)
            )).scalar_one(),
            "diseases": (await session.execute(
                select(func.count()).select_from(ClinDisease)
            )).scalar_one(),
        }
    return ApiResponse.ok({
        "mysql": counts,
        "milvus_disease_total": _disease_store.count(),
        "milvus_guideline_total": _guideline_store.count(),
        "disease_sync": get_sync_status(),
    })


@router.post("/disease-sync", response_model=ApiResponse)
async def trigger_disease_sync() -> ApiResponse:
    """后台触发疾病向量全量重建（幂等，可重复执行）。"""
    status = get_sync_status()
    if status["running"]:
        return ApiResponse.ok({"started": False, "reason": "already_running", "sync": status})
    asyncio.create_task(rebuild_disease_vectors())
    return ApiResponse.ok({"started": True})


@router.post("/reload-rules", response_model=ApiResponse)
async def reload_rules() -> ApiResponse:
    """规则库（科室/红旗/路由/模板）维护后手动刷新内存缓存（正常 60s 自动刷新）。"""
    reset_cache()
    await get_knowledge(force=True)
    return ApiResponse.ok({"ok": True})

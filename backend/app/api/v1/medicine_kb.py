import asyncio
import logging

from fastapi import APIRouter, HTTPException

from app.medicine.repository import MedicineLeafletRepository
from app.medicine.sync import get_sync_status, rebuild_medicine_vectors
from app.rag.medicine_store import MedicineSemanticStore
from app.schemas.common import ApiResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/medicine-kb", tags=["medicine-kb"])

_repo = MedicineLeafletRepository()
_store = MedicineSemanticStore()


@router.get("/status", response_model=ApiResponse)
async def kb_status() -> ApiResponse:
    try:
        mysql_total = await _repo.count_distinct_medicines()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"药品知识库不可达: {exc}") from exc
    status = get_sync_status()
    return ApiResponse.ok(
        {
            "mysql_total": mysql_total,
            "milvus_total": status["milvus_total"],
            "embed_ready": status["embed_ready"],
            "sync": status,
        }
    )


@router.post("/sync", response_model=ApiResponse)
async def trigger_sync() -> ApiResponse:
    status = get_sync_status()
    if status["running"]:
        return ApiResponse.ok({"started": False, "reason": "already_running", "sync": status})
    asyncio.create_task(rebuild_medicine_vectors())
    return ApiResponse.ok({"started": True})

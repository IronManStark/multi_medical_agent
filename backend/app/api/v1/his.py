"""HIS 只读数据接口：住院检索、住院 bundle 预览。"""
from fastapi import APIRouter, Query

from app.his.bundle import build_visit_bundle
from app.his.repository import search_visits
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/his", tags=["his"])


@router.get("/search", response_model=ApiResponse)
async def search_admission(keyword: str = Query(min_length=1, description="住院号/病案号/姓名")) -> ApiResponse:
    rows = await search_visits(keyword, limit=10)
    return ApiResponse.ok({"keyword": keyword, "total": len(rows), "items": rows})


@router.get("/visit/{visit_no}/bundle", response_model=ApiResponse)
async def visit_bundle(visit_no: str) -> ApiResponse:
    # 预览不含正文（正文仅在 Agent 质检时加载，避免响应过大）
    bundle = await build_visit_bundle(visit_no, include_content=False)
    if bundle is None:
        return ApiResponse.ok({"found": False, "visit_no": visit_no})
    bundle["found"] = True
    return ApiResponse.ok(bundle)

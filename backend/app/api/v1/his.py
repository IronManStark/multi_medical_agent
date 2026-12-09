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
    bundle = await build_visit_bundle(visit_no, include_content=False)
    if bundle is None:
        return ApiResponse.ok({"found": False, "visit_no": visit_no})
    bundle["found"] = True
    return ApiResponse.ok(bundle)

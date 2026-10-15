"""结构化质检报告查询接口。"""
from fastapi import APIRouter, HTTPException, Query

from app.schemas.common import ApiResponse
from app.services.qc_report_service import get_report_detail, list_reports

router = APIRouter(prefix="/qc-reports", tags=["qc-reports"])


@router.get("", response_model=ApiResponse)
async def report_list(
    visit_no: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
) -> ApiResponse:
    data = await list_reports(visit_no, page, page_size)
    return ApiResponse.ok(data)


@router.get("/{report_uuid}", response_model=ApiResponse)
async def report_detail(report_uuid: str) -> ApiResponse:
    data = await get_report_detail(report_uuid)
    if data is None:
        raise HTTPException(status_code=404, detail="报告不存在")
    return ApiResponse.ok(data)

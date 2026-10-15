"""体检报告上传、解析与查询接口。

数据流（单一事实源）：multipart 文件 → 服务端落盘 → report_parser 真实抽取文本
→ 写 physical_report 行（parsed_text）→ 返回 report_uuid 供解读/追问使用。
"""
import asyncio
import logging
import os
import re
import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile
from sqlalchemy import select

from app.core.config import settings
from app.infra.mysql import SessionFactory
from app.models.physical_report import PhysicalReport
from app.parsers.report_parser import (
    SUPPORTED_EXTS,
    ReportParseError,
    extract_report_text,
)
from app.schemas.common import ApiResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/physical-reports", tags=["physical-report"])

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_UPLOAD_DIR = os.path.join(_BACKEND_DIR, settings.report_upload_dir)

_SAFE_NAME_RE = re.compile(r"[^\w.\-\u4e00-\u9fa5]+")


@router.post("/upload", response_model=ApiResponse)
async def upload_report(
    file: UploadFile = File(..., description="体检报告：PDF/Word(.docx)/Excel(.xlsx)/图片/TXT"),
    session_uuid: str | None = None,
) -> ApiResponse:
    filename = file.filename or "report"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in SUPPORTED_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持 {ext or '该'} 文件类型，支持 PDF / .docx / .xlsx / JPG·PNG 图片 / TXT",
        )

    content = await file.read()
    max_bytes = settings.report_max_mb * 1024 * 1024
    if not content:
        raise HTTPException(status_code=400, detail="文件为空")
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"文件超过 {settings.report_max_mb}MB 上限，请拆分或压缩后上传",
        )

    # 解析在后台线程执行（OCR 为 CPU 重操作，不阻塞事件循环）
    try:
        parsed = await asyncio.to_thread(
            extract_report_text,
            filename, content,
            ocr_max_pages=settings.report_ocr_max_pages,
        )
    except ReportParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("体检报告解析异常")
        raise HTTPException(status_code=500, detail=f"报告解析失败：{type(exc).__name__}") from exc

    os.makedirs(_UPLOAD_DIR, exist_ok=True)
    safe_name = _SAFE_NAME_RE.sub("_", filename).strip("_")[:120] or "report"
    stored_name = f"{uuid.uuid4().hex}{ext}"
    stored_path = os.path.join(_UPLOAD_DIR, stored_name)
    with open(stored_path, "wb") as f:
        f.write(content)

    report_uuid = uuid.uuid4().hex
    async with SessionFactory() as session:
        row = PhysicalReport(
            report_uuid=report_uuid,
            session_uuid=session_uuid,
            file_name=safe_name,
            file_type=ext.lstrip("."),
            file_path=os.path.join(settings.report_upload_dir, stored_name),
            file_size=len(content),
            parser=parsed.parser,
            page_count=parsed.page_count,
            ocr_pages=parsed.ocr_pages,
            parse_warnings=parsed.warnings,
            parsed_text=parsed.text,
        )
        session.add(row)
        await session.commit()

    logger.info(
        "体检报告上传解析成功 uuid=%s file=%s parser=%s chars=%d",
        report_uuid, safe_name, parsed.parser, len(parsed.text),
    )
    return ApiResponse.ok({
        "report_uuid": report_uuid,
        "file_name": safe_name,
        "file_type": ext.lstrip("."),
        "file_size": len(content),
        "parser": parsed.parser,
        "page_count": parsed.page_count,
        "ocr_pages": parsed.ocr_pages,
        "warnings": parsed.warnings,
        "char_count": len(parsed.text),
        "text_preview": parsed.text[:500],
    })


@router.get("/{report_uuid}", response_model=ApiResponse)
async def get_report(report_uuid: str) -> ApiResponse:
    async with SessionFactory() as session:
        row = (
            await session.execute(
                select(PhysicalReport).where(PhysicalReport.report_uuid == report_uuid)
            )
        ).scalars().first()
        if row is None:
            raise HTTPException(status_code=404, detail="报告不存在")
        return ApiResponse.ok({
            "report_uuid": row.report_uuid,
            "file_name": row.file_name,
            "file_type": row.file_type,
            "file_size": row.file_size,
            "parser": row.parser,
            "page_count": row.page_count,
            "ocr_pages": row.ocr_pages,
            "warnings": row.parse_warnings or [],
            "char_count": len(row.parsed_text or ""),
            "text_preview": (row.parsed_text or "")[:500],
            "indicators": row.indicators or [],
            "abnormal_count": row.abnormal_count,
            "has_analysis": bool(row.analysis_md),
            "created_at": row.created_at,
        })

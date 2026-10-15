"""HIS 只读仓储：住院检索、文书清单、正文聚合。

所有查询都走 visit_no 索引（emr_blws_med_record 617 万行，禁止全表扫描）。
"""
import logging
from dataclasses import asdict, dataclass
from datetime import datetime

from sqlalchemy import asc, or_, select

from app.his.document_taxonomy import DocCategory, classify
from app.his.models import HisMedRecord, HisMedRecordData, HisPatientVisit
from app.infra.his_mysql import HisSessionFactory

logger = logging.getLogger(__name__)

SEX_MAP = {1: "男", 2: "女"}
INHOSPITAL_MAP = {0: "在院", 1: "预出院", 2: "已出院"}

# 单份文书正文字数上限（超长按尾部截断，保留主诉/病史/诊断等前部信息）
PER_DOC_CHAR_LIMIT = 3000
# 单次质检喂给模型的文书正文总字数上限
TOTAL_CONTENT_CHAR_LIMIT = 24000


@dataclass
class HisDocumentMeta:
    med_record_id: str
    doc_name: str
    category_key: str
    category_label: str
    is_core: bool
    record_time: datetime | None
    case_time: datetime | None      # 医生填写时间（时限依据）
    sign_date: datetime | None
    author: str | None
    save_status: int | None         # 0暂存 1提交
    signed: bool
    content_length: int             # 解析正文字数


@dataclass
class HisDocumentContent:
    med_record_id: str
    doc_name: str
    category_label: str
    case_time: datetime | None
    author: str | None
    content: str


def _visit_dict(v: HisPatientVisit) -> dict:
    return {
        "visit_no": v.visit_no,
        "chart_no": v.chart_no,
        "patient_name": v.pt_name,
        "sex": SEX_MAP.get(v.sex, str(v.sex)) if v.sex is not None else None,
        "age": v.age,
        "in_times": v.in_times,
        "admit_time": v.admit_time.isoformat() if v.admit_time else None,
        "in_dept_time": v.in_dept_time.isoformat() if v.in_dept_time else None,
        "discharge_time": v.discharge_time.isoformat() if v.discharge_time else None,
        "department": v.department_name,
        "admit_department": v.admit_department_name,
        "ward": v.ward_name,
        "bed": v.bed,
        "attending_doctor": v.zz_physician_name,
        "resident_doctor": v.zy_physician_name,
        "inhospital_status": INHOSPITAL_MAP.get(v.inhospital_status, str(v.inhospital_status)),
        "med_record_status": v.med_record_status,
        "surgical_patient": bool(v.surgical_patient) if v.surgical_patient is not None else None,
        "zy_days": v.zy_days,
        "tags": v.tag if isinstance(v.tag, list) else None,
    }


async def search_visits(keyword: str, limit: int = 10) -> list[dict]:
    """按住院号 / 病案号 / 姓名检索最近住院记录。"""
    kw = keyword.strip()
    if not kw:
        return []
    async with HisSessionFactory() as session:
        stmt = select(HisPatientVisit).where(
            or_(
                HisPatientVisit.visit_no == kw,
                HisPatientVisit.chart_no == kw,
                HisPatientVisit.pt_name.like(f"%{kw}%"),
            )
        ).order_by(HisPatientVisit.admit_time.desc()).limit(limit)
        rows = (await session.execute(stmt)).scalars().all()
        results = []
        for v in rows:
            doc_count = await _count_valid_docs(session, v.visit_no)
            item = _visit_dict(v)
            item["document_count"] = doc_count
            results.append(item)
        return results


async def _count_valid_docs(session, visit_no: str) -> int:
    from sqlalchemy import func

    return (
        await session.execute(
            select(func.count())
            .select_from(HisMedRecord)
            .where(HisMedRecord.visit_no == visit_no, HisMedRecord.del_flag == 0)
        )
    ).scalar_one()


async def get_visit(visit_no: str) -> dict | None:
    async with HisSessionFactory() as session:
        v = (
            (
                await session.execute(
                    select(HisPatientVisit).where(HisPatientVisit.visit_no == visit_no)
                )
            )
            .scalars()
            .first()
        )
        return _visit_dict(v) if v else None


async def list_visit_documents(visit_no: str) -> list[HisDocumentMeta]:
    """列出某次住院全部有效(del=0)文书，带类别与正文字数。"""
    async with HisSessionFactory() as session:
        docs = (
            (
                await session.execute(
                    select(HisMedRecord)
                    .where(
                        HisMedRecord.visit_no == visit_no,
                        HisMedRecord.del_flag == 0,
                    )
                    .order_by(asc(HisMedRecord.case_time), asc(HisMedRecord.record_time))
                )
            )
            .scalars()
            .all()
        )
        ids = [d.med_record_id for d in docs]
        content_len_map: dict[str, int] = {}
        if ids:
            data_rows = (
                (
                    await session.execute(
                        select(HisMedRecordData.med_record_id, HisMedRecordData.content).where(
                            HisMedRecordData.med_record_id.in_(ids)
                        )
                    )
                )
                .all()
            )
            content_len_map = {r[0]: len(r[1] or "") for r in data_rows}

        metas: list[HisDocumentMeta] = []
        for d in docs:
            cat: DocCategory = classify(d.sub_record_type_name or d.content_name)
            metas.append(
                HisDocumentMeta(
                    med_record_id=d.med_record_id,
                    doc_name=d.sub_record_type_name or d.content_name or "未命名文书",
                    category_key=cat.key,
                    category_label=cat.label,
                    is_core=cat.is_core,
                    record_time=d.record_time,
                    case_time=d.case_time,
                    sign_date=d.sign_date,
                    author=d.record_user_name,
                    save_status=d.save_status,
                    signed=bool(d.sign_date or (d.sign_physicians or "").strip()),
                    content_length=content_len_map.get(d.med_record_id, 0),
                )
            )
        return metas


async def get_document_contents(
    visit_no: str, med_record_ids: list[str]
) -> list[HisDocumentContent]:
    """取文书正文：data 表 content 优先，缺失时回退主表 content/original_content。"""
    if not med_record_ids:
        return []
    async with HisSessionFactory() as session:
        records = {
            r.med_record_id: r
            for r in (
                (
                    await session.execute(
                        select(HisMedRecord).where(
                            HisMedRecord.visit_no == visit_no,
                            HisMedRecord.med_record_id.in_(med_record_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
        }
        data_map: dict[str, str] = {}
        data_rows = (
            await session.execute(
                select(HisMedRecordData.med_record_id, HisMedRecordData.content).where(
                    HisMedRecordData.med_record_id.in_(med_record_ids)
                )
            )
        ).all()
        for med_id, content in data_rows:
            if content and content.strip():
                data_map[med_id] = content

        out: list[HisDocumentContent] = []
        for med_id in med_record_ids:
            meta = records.get(med_id)
            if meta is None:
                continue
            # 1) data 表解析正文；2) 主表 content；3) 主表 original_content
            body = (
                data_map.get(med_id)
                or (meta.content or "").strip()
                or (meta.original_content or "").strip()
            )
            if not body:
                continue
            cat = classify(meta.sub_record_type_name or meta.content_name)
            if len(body) > PER_DOC_CHAR_LIMIT:
                body = body[:PER_DOC_CHAR_LIMIT] + "……（正文过长，已截断）"
            out.append(
                HisDocumentContent(
                    med_record_id=med_id,
                    doc_name=meta.sub_record_type_name or meta.content_name or "未命名文书",
                    category_label=cat.label,
                    case_time=meta.case_time,
                    author=meta.record_user_name,
                    content=body,
                )
            )
        return out

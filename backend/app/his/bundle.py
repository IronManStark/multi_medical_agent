"""住院级质检 bundle 装配：患者信息 + 全部文书元数据 + 核心文书正文 + 确定性预检。"""
import logging
from collections import Counter

from app.his.deadline_check import run_deadline_checks
from app.his.repository import (
    TOTAL_CONTENT_CHAR_LIMIT,
    HisDocumentContent,
    HisDocumentMeta,
    get_document_contents,
    get_visit,
    list_visit_documents,
)

logger = logging.getLogger(__name__)

# 核心正文喂给模型时的类别优先级（入院/首次病程/查房/病程/抢救/手术/出院在前）
CONTENT_PRIORITY = [
    "admission_record",
    "first_progress",
    "attending_round",
    "daily_progress",
    "rescue_record",
    "surgery_record",
    "discharge_record",
    "consultation",
    "transfer_record",
    "transfusion_record",
    "consent",
    "other",
    "nursing_misc",
]


async def build_visit_bundle(visit_no: str, include_content: bool = True) -> dict | None:
    visit = await get_visit(visit_no)
    if visit is None:
        return None

    documents = await list_visit_documents(visit_no)
    findings = run_deadline_checks(visit, documents)

    # 类别统计
    category_counter = Counter(d.category_label for d in documents)
    core_docs = [d for d in documents if d.is_core and d.content_length > 0]

    contents: list[HisDocumentContent] = []
    truncated = False
    if include_content and core_docs:
        ordered = sorted(
            core_docs,
            key=lambda d: (
                CONTENT_PRIORITY.index(d.category_key)
                if d.category_key in CONTENT_PRIORITY
                else 99
            ),
        )
        ordered_ids = [d.med_record_id for d in ordered]
        order_index = {mid: i for i, mid in enumerate(ordered_ids)}
        raw_contents = await get_document_contents(visit_no, ordered_ids)
        # 按类别优先级（同类别按填写时间先后）排序
        raw_contents.sort(key=lambda c: order_index.get(c.med_record_id, 99))
        # 总量控制：按优先级保前留后（前部文书通常含诊断与核心病史）
        used = 0
        kept: list[HisDocumentContent] = []
        for c in raw_contents:
            if used >= TOTAL_CONTENT_CHAR_LIMIT:
                truncated = True
                break
            kept.append(c)
            used += len(c.content)
        contents = kept

    return {
        "visit": visit,
        "document_total": len(documents),
        "category_summary": dict(category_counter),
        "documents": [_meta_dict(d) for d in documents],
        "core_document_with_content": len(contents),
        "content_truncated": truncated,
        "deadline_findings": findings,
        "contents": [_content_dict(c) for c in contents],
    }


def _meta_dict(d: HisDocumentMeta) -> dict:
    return {
        "med_record_id": d.med_record_id,
        "doc_name": d.doc_name,
        "category": d.category_label,
        "is_core": d.is_core,
        "record_time": d.record_time.isoformat() if d.record_time else None,
        "case_time": d.case_time.isoformat() if d.case_time else None,
        "sign_date": d.sign_date.isoformat() if d.sign_date else None,
        "author": d.author,
        "save_status": d.save_status,
        "signed": d.signed,
        "content_length": d.content_length,
    }


def _content_dict(c: HisDocumentContent) -> dict:
    return {
        "doc_name": c.doc_name,
        "category": c.category_label,
        "case_time": c.case_time.isoformat() if c.case_time else None,
        "author": c.author,
        "content": c.content,
    }

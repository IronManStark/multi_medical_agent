"""临床数据函数（function calling）—— 直连 HIS 只读库。

质检以"患者 + 一次住院(visit_no)"为边界：
- search_his_admission：按住院号/病案号/姓名检索住院
- fetch_admission_overview：取一次住院基本信息
- list_admission_documents：列本次住院全部文书（含类别/时限字段）
- get_document_content：取单份文书解析正文
"""
from app.his.repository import (
    get_document_contents,
    get_visit,
    list_visit_documents,
    search_visits,
)
from app.tools.registry import tool_function


@tool_function(
    name="search_his_admission",
    description="当用户给出住院号、病案号或患者姓名时，先调用本函数检索 HIS 中的住院就诊，"
    "返回候选列表（住院号 visit_no、患者、科室、入出院时间、文书数）。",
    parameters={
        "type": "object",
        "properties": {
            "keyword": {"type": "string", "description": "住院号/病案号/患者姓名"},
        },
        "required": ["keyword"],
    },
    tags=["clinical"],
)
async def search_his_admission(keyword: str) -> dict:
    rows = await search_visits(keyword, limit=10)
    return {"total": len(rows), "admissions": rows}


@tool_function(
    name="fetch_admission_overview",
    description="按住院号(visit_no)获取一次住院就诊基本信息：患者、科室、主治、入出院时间、在院状态。",
    parameters={
        "type": "object",
        "properties": {"visit_no": {"type": "string", "description": "住院号(本次住院编号)"}},
        "required": ["visit_no"],
    },
    tags=["clinical"],
)
async def fetch_admission_overview(visit_no: str) -> dict:
    visit = await get_visit(visit_no)
    return visit or {"found": False, "visit_no": visit_no}


@tool_function(
    name="list_admission_documents",
    description="列出某次住院的全部有效医疗文书清单（含类别、书写时间 case_time、提交状态、正文字数），"
    "用于住院级整份病历的完整性与时限性核查。",
    parameters={
        "type": "object",
        "properties": {"visit_no": {"type": "string", "description": "住院号"}},
        "required": ["visit_no"],
    },
    tags=["clinical"],
)
async def list_admission_documents(visit_no: str) -> dict:
    metas = await list_visit_documents(visit_no)
    return {
        "visit_no": visit_no,
        "total": len(metas),
        "documents": [
            {
                "med_record_id": m.med_record_id,
                "doc_name": m.doc_name,
                "category": m.category_label,
                "is_core": m.is_core,
                "case_time": m.case_time.isoformat() if m.case_time else None,
                "record_time": m.record_time.isoformat() if m.record_time else None,
                "author": m.author,
                "save_status": m.save_status,
                "content_length": m.content_length,
            }
            for m in metas
        ],
    }


@tool_function(
    name="get_document_content",
    description="按 med_record_id 获取一份医疗文书的纯文本正文（HIS 解析原文）。",
    parameters={
        "type": "object",
        "properties": {
            "visit_no": {"type": "string", "description": "住院号"},
            "med_record_id": {"type": "string", "description": "文书记录ID"},
        },
        "required": ["visit_no", "med_record_id"],
    },
    tags=["clinical"],
)
async def get_document_content(visit_no: str, med_record_id: str) -> dict:
    rows = await get_document_contents(visit_no, [med_record_id])
    if not rows:
        return {"found": False, "med_record_id": med_record_id}
    c = rows[0]
    return {
        "found": True,
        "doc_name": c.doc_name,
        "case_time": c.case_time.isoformat() if c.case_time else None,
        "author": c.author,
        "content": c.content,
    }

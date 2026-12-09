from dataclasses import dataclass

CORE_DOC_PATTERNS: list[tuple[str, str]] = [
    ("admission_record", "入院记录"),
    ("first_progress", "首次病程"),
    ("attending_round", "主治.*查房|上级医师.*查房"),
    ("daily_progress", "病程记录"),
    ("rescue_record", "抢救"),
    ("surgery_record", "手术记录"),
    ("discharge_record", "出院记录|死亡记录|死亡病例讨论"),
    ("consultation", "会诊"),
    ("transfer_record", "转科记录|交接班记录"),
    ("transfusion_record", "输血记录"),
    ("consent", "知情同意|同意书|告知书"),
]

NON_CORE_HINTS = (
    "护理", "评估表", "评估单", "评估及治疗", "健康教育", "通知单", "须知",
    "体温单", "医嘱单", "申请单", "高拍", "自理能力", "风险筛查", "监控记录",
    "记录单", "核查表", "登记", "图片病历", "诊断证明", "处方",
)


@dataclass
class DocCategory:
    key: str
    label: str
    is_core: bool


def classify(doc_name: str | None) -> DocCategory:
    import re

    name = doc_name or ""
    for key, pattern in CORE_DOC_PATTERNS:
        if re.search(pattern, name):
            labels = {
                "admission_record": "入院记录",
                "first_progress": "首次病程记录",
                "attending_round": "上级医师查房记录",
                "daily_progress": "病程记录",
                "rescue_record": "抢救记录",
                "surgery_record": "手术记录",
                "discharge_record": "出院/死亡记录",
                "consultation": "会诊记录",
                "transfer_record": "转科/交接班记录",
                "transfusion_record": "输血记录",
                "consent": "知情同意书",
            }
            return DocCategory(key=key, label=labels[key], is_core=True)
    for hint in NON_CORE_HINTS:
        if hint in name:
            return DocCategory(key="nursing_misc", label="护理/评估/事务类", is_core=False)
    return DocCategory(key="other", label="其他文书", is_core=False)

"""住院病历时限性/完整性确定性预检。

原则：时间差由系统计算（可验证事实），LLM 不做时间算术，只基于这些事实给结论。
依据条文（与知识库 rule_code 对应）：
  WB-007    入院记录 ≤ 入院后 24h
  WB-008    首次病程记录 ≤ 入院后 8h
  WB-022-3  主治医师首次查房记录 ≤ 入院后 48h
  WB-020    出院记录 ≤ 出院后 24h
  WB-022-6  抢救记录：抢救结束后 6h 内补记（库中无抢救结束时间，仅做存在性与标注提示）
"""
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.his.repository import HisDocumentMeta


@dataclass
class DeadlineRule:
    category_key: str
    doc_label: str
    rule_code: str             # 浙江2021评分表官方编码
    national_code: str         # 对应国家规范条文
    limit_hours: int
    start_event: str           # admit / discharge
    deduction: float
    veto: bool                 # 浙江表是否单项否决
    rule_text: str


# 浙江2021口径：入院24h/首次病程8h/查房48h 超时各扣5分（非否决）；
# 出院（死亡）记录24h 未完成 = 单项否决；抢救记录6h 未完成 = 单项否决
DEADLINE_RULES = [
    DeadlineRule(
        "admission_record", "入院记录", "ZJ2021-02-R12", "WB-007", 24, "admit",
        5.0, False, "入院记录于患者入院24小时内完成，未在24小时内完成扣5分",
    ),
    DeadlineRule(
        "first_progress", "首次病程记录", "ZJ2021-03-R43", "WB-008", 8, "admit",
        5.0, False, "首次病程记录于患者入院8小时内完成，未在8小时内完成扣5分",
    ),
    DeadlineRule(
        "attending_round", "主治医师首次查房记录", "ZJ2021-04-R50", "WB-022-3", 48, "admit",
        5.0, False, "主治以上职称医师首次查房记录于入院48小时内完成，未完成扣5分",
    ),
    DeadlineRule(
        "discharge_record", "出院（死亡）记录", "ZJ2021-06-R112", "WB-020", 24, "discharge",
        10.0, True, "出院（死亡）记录未在24小时内完成单项否决",
    ),
]

# 住院必须具备的核心文书类别（完整性检查）
REQUIRED_CORE_CATEGORIES = {
    "admission_record": "入院记录",
    "first_progress": "首次病程记录",
    "daily_progress": "病程记录",
    "discharge_record": "出院记录",
}


def _fmt_dt(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%d %H:%M") if dt else None


def run_deadline_checks(
    visit: dict, documents: list[HisDocumentMeta]
) -> list[dict]:
    """对一次住院做时限/签名/暂存类确定性检查，返回问题事实清单。"""
    findings: list[dict] = []
    admit = _parse(visit.get("admit_time"))
    discharge = _parse(visit.get("discharge_time"))
    in_hospital = visit.get("inhospital_status") != "已出院"

    # 每个类别取首份已提交/有效文书
    first_by_cat: dict[str, HisDocumentMeta] = {}
    for doc in documents:
        if not doc.is_core:
            continue
        first_by_cat.setdefault(doc.category_key, doc)

    # 1) 时限
    for rule in DEADLINE_RULES:
        start = admit if rule.start_event == "admit" else discharge
        doc = first_by_cat.get(rule.category_key)
        if rule.category_key == "discharge_record" and in_hospital:
            continue  # 未出院不检查出院记录
        event_label = "入院" if rule.start_event == "admit" else "出院"
        if start is None:
            findings.append(_issue(rule, "missing_baseline", doc,
                                   f"缺少{event_label}时间，无法校验时限"))
            continue
        if doc is None:
            findings.append(_issue(
                rule, "missing", None,
                f"未找到{rule.doc_label}（要求{event_label}后{rule.limit_hours}小时内完成）",
            ))
            continue
        when = doc.case_time
        if when is None:
            findings.append(_issue(rule, "no_case_time", doc,
                                   f"{doc.doc_name} 缺少医生填写时间(case_time)，无法校验时限"))
            continue
        delta = when - start
        limit = timedelta(hours=rule.limit_hours)
        if rule.start_event == "discharge" and delta < timedelta(0):
            # 出院记录在出院手续办结前提前书写属医院常见做法，规范只约束"出院后24h内"，豁免
            continue
        if delta < timedelta(0):
            findings.append(_issue(
                rule, "time_anomaly", doc,
                f"{rule.doc_label}填写时间({_fmt_dt(when)})早于{event_label}"
                f"时间({_fmt_dt(start)})，时间逻辑异常",
                elapsed_hours=round(delta.total_seconds() / 3600, 1),
            ))
        elif delta > limit:
            findings.append(_issue(
                rule, "overdue", doc,
                f"{rule.doc_label}超时：{event_label}{_fmt_dt(start)}，文书填写{_fmt_dt(when)}，"
                f"用时{delta.total_seconds()/3600:.1f}小时，超过{rule.limit_hours}小时时限"
                f"{(delta - limit).total_seconds()/3600:.1f}小时",
                elapsed_hours=round(delta.total_seconds() / 3600, 1),
                over_hours=round((delta - limit).total_seconds() / 3600, 1),
            ))

    # 2) 抢救记录存在性（浙江表 R82：未在抢救结束6小时内完成=单项否决；
    #    库中无抢救结束时间，系统无法自动判定，列为人工核对）
    rescue_docs = [d for d in documents if d.category_key == "rescue_record"]
    for d in rescue_docs:
        findings.append({
            "severity": "A",
            "rule_code": "ZJ2021-04-R82",
            "national_code": "WB-022-6",
            "type": "manual_verify",
            "doc_name": d.doc_name,
            "case_time": _fmt_dt(d.case_time),
            "deduction": 10.0,
            "veto": False,   # 人工核对项默认不计否决，核实超时后人工升级
            "message": "存在抢救记录，需人工核对：是否在抢救结束后6小时内完成（浙江2021表：超时为单项否决）、"
                       "时间是否具体到分钟、与抢救医嘱是否一致",
        })

    # 3) 核心文书仍为暂存
    # （注：该 HIS 的 sign_date/sign_physicians 全库为空，电子签名在其他系统，
    #  不基于这两个字段做签名判空，避免 100% 误报）
    for d in documents:
        if d.is_core and d.save_status == 0:
            findings.append({
                "severity": "C",
                "rule_code": None,
                "type": "draft",
                "doc_name": d.doc_name,
                "case_time": _fmt_dt(d.case_time),
                "message": f"{d.doc_name} 仍为暂存状态，未正式提交",
            })

    # 4) 完整性：必需类别缺失（未出院时豁免出院记录）
    # 浙江2021对应：首次病程录缺失 R43(扣5)、日常病程缺失 R64(扣2/处)、
    # 出院记录缺失 R112(否决)；入院记录缺失按 R12 时限项口径(扣5)
    MISSING_MAP = {
        "admission_record": ("ZJ2021-02-R12", 5.0, False),
        "first_progress": ("ZJ2021-03-R43", 5.0, False),
        "daily_progress": ("ZJ2021-04-R64", 2.0, False),
        "discharge_record": ("ZJ2021-06-R112", 10.0, True),
    }
    present = set(first_by_cat.keys())
    for key, label in REQUIRED_CORE_CATEGORIES.items():
        if key not in present and not (key == "discharge_record" and in_hospital):
            code, deduction, veto = MISSING_MAP[key]
            findings.append({
                "severity": "A" if veto else "B",
                "rule_code": code,
                "type": "missing_required",
                "doc_name": label,
                "deduction": deduction,
                "veto": veto,
                "message": f"缺少必需文书：{label}"
                         + ("（浙江2021表：单项否决）" if veto else ""),
            })

    return findings


def _issue(rule: DeadlineRule, issue_type: str, doc: HisDocumentMeta | None,
           message: str, **extra) -> dict:
    out = {
        "severity": "A" if rule.veto else "B",
        "rule_code": rule.rule_code,
        "national_code": rule.national_code,
        "type": issue_type,
        "doc_name": doc.doc_name if doc else rule.doc_label,
        "case_time": _fmt_dt(doc.case_time) if doc else None,
        "rule_text": rule.rule_text,
        "deduction": rule.deduction,
        "veto": rule.veto,
        "message": message,
    }
    out.update(extra)
    return out


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None

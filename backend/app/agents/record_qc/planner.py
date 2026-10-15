"""Planning 节点：把"住院级质检"任务拆解为可执行的维度检查计划。

计划分两层：
- 确定性层（系统必查）：时限、完整性、暂存——由代码保证；
- 语义层（LLM 规划）：结合本次住院的文书构成与标签（手术/输血/危重等），
  动态决定重点检查维度（一致性、知情同意、诊疗闭环、拷贝复制等），
  无 LLM 时使用内置默认维度。
"""
import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.record_qc.state import QcGraphState
from app.llm.factory import build_chat_model

logger = logging.getLogger(__name__)

# 默认语义检查维度（与知识库 check_dimension 对齐）
DEFAULT_DIMENSIONS = [
    {
        "key": "consistency",
        "name": "前后一致性",
        "focus": "出入院诊断演变、主诉与现病史时间、体征/数值在不同文书间是否矛盾",
    },
    {
        "key": "consent",
        "name": "知情同意",
        "focus": "手术/输血/特殊治疗/病危通知等同意书签署主体、时间与实际诊疗顺序",
    },
    {
        "key": "completeness",
        "name": "内容完整性",
        "focus": "查房意见是否有实质指导、出院记录治疗经过是否覆盖关键诊疗节点",
    },
    {
        "key": "copy_check",
        "name": "拷贝复制",
        "focus": "性别年龄左右侧等张冠李戴、模板残留、签名身份矛盾",
    },
    {
        "key": "clinical_logic",
        "name": "诊疗逻辑闭环",
        "focus": "异常检验检查是否有分析处置、诊断是否有依据、会诊意见是否落实",
    },
]

PLANNER_SYSTEM_PROMPT = """你是病历质控的计划员。根据本次住院的基本信息与已聚合的文书构成，
输出一份 JSON 质检计划，决定语义层面的重点检查维度（确定性时限/缺失检查系统已自动完成，不要重复）。
输出格式（仅输出 JSON，不要输出多余文字）：
{
  "dimensions": [{"key":"英文标识","name":"维度名","focus":"本次检查重点(结合病例特征，一句话)"}],
  "case_flags": ["从病例特征中识别的重点标签，如 transfusion/surgery/death/critical/consultation"],
  "notes": "本次计划的整体说明，一句话"
}
维度 3~6 个，优先围绕病例实际特征（有输血必查知情同意与血型一致性等）。"""


async def plan_node(state: QcGraphState) -> dict:
    scope = state.get("clinical_scope")
    bundle = state.get("qc_bundle")

    # 非住院质检不需要质检计划
    if state.get("intent") != "quality_check" or not bundle:
        return {"plan": None}

    v = bundle["visit"]
    case_hint = {
        "department": v.get("department"),
        "surgical_patient": v.get("surgical_patient"),
        "tags": v.get("tags"),
        "category_summary": bundle.get("category_summary"),
        "finding_count": len(bundle.get("deadline_findings", [])),
    }

    llm = build_chat_model(state.get("model_name"), temperature=0)
    if llm is not None:
        try:
            resp = await llm.ainvoke(
                [
                    SystemMessage(content=PLANNER_SYSTEM_PROMPT),
                    HumanMessage(content=json.dumps(case_hint, ensure_ascii=False)),
                ]
            )
            plan = _safe_json(resp.content)
            if plan and isinstance(plan.get("dimensions"), list) and plan["dimensions"]:
                plan["planner"] = "llm"
                return {"plan": plan}
        except Exception as exc:  # noqa: BLE001
            logger.warning("规划节点降级为默认维度: %s", exc)

    # 降级：默认维度 + 按病例标签挑选重点
    flags = _derive_flags(case_hint)
    return {
        "plan": {
            "planner": "fallback",
            "dimensions": DEFAULT_DIMENSIONS,
            "case_flags": flags,
            "notes": "LLM 不可用，使用默认质检维度计划",
        }
    }


def _derive_flags(hint: dict) -> list[str]:
    flags: list[str] = []
    cats = hint.get("category_summary") or {}
    if any("输血" in k for k in cats):
        flags.append("transfusion")
    if hint.get("surgical_patient"):
        flags.append("surgery")
    if any("抢救" in k for k in cats):
        flags.append("rescue")
    if any("会诊" in k for k in cats):
        flags.append("consultation")
    raw_tags = hint.get("tags") or []
    tag_map = {"1": "death", "2": "transfusion", "3": "critical", "5": "rescue", "7": "surgery"}
    for t in raw_tags:
        if str(t) in tag_map:
            flags.append(tag_map[str(t)])
    return sorted(set(flags))


def _safe_json(text: str | None) -> dict | None:
    if not text:
        return None
    t = text.strip()
    # 去掉可能的 ```json 围栏
    if t.startswith("```"):
        t = t.strip("`")
        t = t[t.find("{") : t.rfind("}") + 1] if "{" in t else t
    try:
        return json.loads(t)
    except (json.JSONDecodeError, ValueError):
        s, e = t.find("{"), t.rfind("}")
        if s >= 0 and e > s:
            try:
                return json.loads(t[s : e + 1])
            except json.JSONDecodeError:
                return None
    return None

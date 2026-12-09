"""体检报告解读子图节点。

链路：
  load_report   按 report_uuid 读 PhysicalReport（解析文本是唯一事实源；支持跨轮沿用）
  → extract     LLM 从真实解析文本誊抄指标 → 系统用参考范围确定性判读
  → respond     整篇解读 或 针对报告追问（含多轮）
"""
import asyncio
import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.memory import load_working_state, save_working_state
from app.agents.physical_report.prompts import (
    EXTRACT_INDICATORS_PROMPT,
    GENERIC_ANALYZE_HINTS,
    INTERPRET_SYSTEM_PROMPT,
    QA_SYSTEM_PROMPT,
)
from app.agents.physical_report.state import ReportGraphState
from app.llm.factory import build_chat_model, extract_json, FINAL_ANSWER_TAG
from app.models.physical_report import PhysicalReport
from app.physical.reference import judge_indicator
from app.infra.mysql import SessionFactory
from sqlalchemy import select

logger = logging.getLogger(__name__)

WORKING_KEY = "physical_last_report"
MAX_TEXT_FOR_EXTRACT = 18000
LLM_TIMEOUT_SECONDS = 150  # 外部模型偶发长挂时，超时降级为确定性排版，避免用户无限等待


def _build_model(model_name: str | None, temperature: float = 0.3):
    # request_timeout 透传给 ChatOpenAI，限制单次调用最长等待
    return build_chat_model(model_name, temperature=temperature,
                            request_timeout=LLM_TIMEOUT_SECONDS)


# ---------------------------------------------------------- 加载报告
async def load_report_node(state: ReportGraphState) -> dict:
    report_id = state.get("report_id")
    if not report_id and state.get("session_uuid"):
        working = await load_working_state(state["session_uuid"])
        report_id = working.get(WORKING_KEY)

    if not report_id:
        return {
            "answer": "请先上传体检报告（支持 PDF、Word、Excel、JPG/PNG 照片、TXT），"
                      "上传成功后点击「解读这份报告」，我再为你逐项分析。",
            "model_used": None, "report": None,
        }

    async with SessionFactory() as session:
        row = (
            await session.execute(
                select(PhysicalReport).where(PhysicalReport.report_uuid == report_id)
            )
        ).scalars().first()
        if row is None:
            return {
                "answer": "未找到你上传的报告记录，请重新上传后再解读。",
                "model_used": None, "report": None,
            }
        report = {
            "id": row.id,
            "report_uuid": row.report_uuid,
            "file_name": row.file_name,
            "parser": row.parser,
            "parsed_text": row.parsed_text,
            "parse_warnings": row.parse_warnings or [],
            "indicators": row.indicators or [],
            "analysis_md": row.analysis_md,
        }

    if state.get("session_uuid"):
        await save_working_state(state["session_uuid"], {WORKING_KEY: report_id})

    user_input = state.get("user_input", "")
    wants_analysis = (
        not report["indicators"]
        or not user_input
        or any(h in user_input for h in GENERIC_ANALYZE_HINTS)
        or len(user_input) <= 6
    )
    return {"report": report, "mode": "interpret" if wants_analysis else "qa"}


# ---------------------------------------------------------- 指标抽取与判读
async def extract_indicators_node(state: ReportGraphState) -> dict:
    report = state.get("report")
    if not report:
        return {}
    if report.get("indicators"):
        indicators = report["indicators"]
        patient_sex = None
    else:
        indicators, patient_sex = await _extract_and_judge(state, report["parsed_text"])
        report["indicators"] = indicators
    abnormal = [i for i in indicators if i.get("status") in ("high", "low", "abnormal")]
    order = {"high": 0, "low": 1, "abnormal": 2, "normal": 3, "unknown": 4}
    indicators.sort(key=lambda i: (order.get(i.get("status"), 9), i.get("group", ""), i.get("name", "")))
    return {"indicators": indicators, "abnormal": abnormal, "patient_sex": patient_sex}


async def _extract_and_judge(state: ReportGraphState, parsed_text: str) -> tuple[list[dict], str | None]:
    llm = _build_model(state.get("model_name"), temperature=0)
    raw_items: list[dict] = []
    patient_sex = None

    if llm is not None:
        try:
            resp = await asyncio.wait_for(
                llm.ainvoke(
                    [
                        SystemMessage(content=EXTRACT_INDICATORS_PROMPT),
                        HumanMessage(content=f"【报告原文】\n{parsed_text[:MAX_TEXT_FOR_EXTRACT]}"),
                    ]
                ),
                timeout=LLM_TIMEOUT_SECONDS,
            )
            data = extract_json(resp.content)
            raw_items = data.get("indicators") if isinstance(data, dict) else []
            sex = (data.get("patient_sex") if isinstance(data, dict) else None)
            patient_sex = "M" if sex and "男" in str(sex) else "F" if sex and "女" in str(sex) else None
        except asyncio.TimeoutError:
            logger.warning("指标抽取 LLM 调用超过 %ss，降级为空指标", LLM_TIMEOUT_SECONDS)
            raw_items = []
        except Exception as exc:  # noqa: BLE001
            logger.warning("指标结构化抽取失败: %s", exc)
            raw_items = []

    if not isinstance(raw_items, list):
        raw_items = []

    # 确定性判读：系统按报告范围/参考库计算 status，LLM 不参与异常判定
    indicators: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in raw_items[:120]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        value = str(item.get("value") or "").strip()
        if not name or not value or len(name) > 32:
            continue
        key = (name, value)
        if key in seen:
            continue
        seen.add(key)
        judged = await judge_indicator(
            name, value,
            printed_ref=(str(item.get("reference") or "").strip() or None),
            unit=(str(item.get("unit") or "").strip() or None),
            sex=patient_sex,
        )
        indicators.append({
            "name": name,
            "value": value,
            "unit": judged.get("unit") or str(item.get("unit") or ""),
            "reference": str(item.get("reference") or "").strip(),
            "group": str(item.get("group") or "其他")[:16],
            "status": judged["status"],
            "ref_low": judged["ref_low"],
            "ref_high": judged["ref_high"],
            "ref_source": judged["ref_source"],
            "clinical_note": judged["clinical_note"],
        })
    return indicators, patient_sex


# ---------------------------------------------------------- 生成回复
async def respond_node(state: ReportGraphState) -> dict:
    report = state.get("report")
    if not report:
        return {}  # load 节点已给出引导语

    from app.core.config import settings
    llm = _build_model(state.get("model_name"))
    ep = settings.get_endpoint(state.get("model_name"))
    used = ep.model if ep else None

    indicators = state.get("indicators") or []
    history_msgs = _history_messages(state.get("history_messages") or [])
    if not llm:
        return {
            "answer": _deterministic_report_text(state, report, indicators),
            "model_used": None,
            **_report_payload(report, indicators, state),
        }

    if state.get("mode") == "qa":
        system = QA_SYSTEM_PROMPT
        user_content = _build_qa_payload(state, report, indicators)
    else:
        system = INTERPRET_SYSTEM_PROMPT
        user_content = _build_interpret_payload(state, report, indicators)

    try:
        resp = await asyncio.wait_for(
            llm.ainvoke([
                SystemMessage(content=system),
                *history_msgs[-4:],
                HumanMessage(content=user_content),
            ], config={"tags": [FINAL_ANSWER_TAG]}),
            timeout=LLM_TIMEOUT_SECONDS,
        )
        answer = resp.content
    except asyncio.TimeoutError:
        logger.warning("报告解读 LLM 调用超过 %ss，降级为确定性排版", LLM_TIMEOUT_SECONDS)
        answer = _deterministic_report_text(state, report, indicators)
        answer = ("（模型解读服务响应超时，以下为系统按参考范围自动生成的指标小结，"
                  "你可以稍后再试获取完整解读）\n\n" + answer)
        used = None
    except Exception as exc:  # noqa: BLE001
        logger.warning("体检报告生成失败，降级为确定性排版: %s", exc)
        answer = _deterministic_report_text(state, report, indicators)
        used = None

    return {"answer": answer, "model_used": used,
            **_report_payload(report, indicators, state)}


def _report_payload(report, indicators, state) -> dict:
    abnormal = state.get("abnormal") or [
        i for i in indicators if i.get("status") in ("high", "low", "abnormal")
    ]
    return {
        "report_uuid": report["report_uuid"],
        "report_name": report["file_name"],
        "report_summary": {
            "file_name": report["file_name"],
            "parser": report["parser"],
            "total": len(indicators),
            "abnormal_count": len(abnormal),
            "abnormal": abnormal,
            "indicators": indicators,
        },
    }


async def persist_node(state: ReportGraphState) -> dict:
    report = state.get("report")
    indicators = state.get("indicators")
    if not report or not indicators or state.get("mode") != "interpret":
        return {}
    try:
        async with SessionFactory() as session:
            row = (
                await session.execute(
                    select(PhysicalReport).where(
                        PhysicalReport.report_uuid == report["report_uuid"]
                    )
                )
            ).scalars().first()
            if row is not None:
                row.indicators = indicators
                row.abnormal_count = len(state.get("abnormal") or [])
                row.analysis_md = state.get("answer")
                row.model_used = state.get("model_used")
                await session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("体检报告解读结果落库失败: %s", exc)
    return {}


# ------------------------------------------------------------------ 辅助
def _history_messages(history):
    from langchain_core.messages import AIMessage, HumanMessage
    out = []
    for item in history:
        if item["role"] == "user":
            out.append(HumanMessage(content=item["content"][:600]))
        else:
            out.append(AIMessage(content=item["content"][:1200]))
    return out[-4:]


def _indicator_lines(indicators: list[dict]) -> str:
    lines = []
    for i in indicators:
        status_cn = {"high": "偏高", "low": "偏低", "abnormal": "异常",
                     "normal": "正常", "unknown": "未判读"}.get(i["status"], i["status"])
        ref = i.get("reference") or (
            f'{i["ref_low"]}~{i["ref_high"]}' if i.get("ref_low") is not None or i.get("ref_high") is not None else ""
        )
        note = f"｜临床提示：{i['clinical_note']}" if i.get("clinical_note") else ""
        lines.append(
            f"- [{i['group']}] {i['name']}：{i['value']} {i.get('unit') or ''}"
            f"｜参考：{ref or '未标注'}｜系统判读：{status_cn}{note}"
        )
    return "\n".join(lines)


def _build_interpret_payload(state, report, indicators) -> str:
    abnormal = state.get("abnormal") or []
    warnings = report.get("parse_warnings") or []
    return (
        f"【文件】{report['file_name']}（解析方式：{report['parser']}）\n"
        + (f"【解析提示】{'；'.join(warnings)}\n" if warnings else "")
        + f"【指标判读结果】（共 {len(indicators)} 项，异常 {len(abnormal)} 项，"
          f"异常/正常已由系统判定，不得改判）\n{_indicator_lines(indicators) or '（未抽取到数值指标）'}\n\n"
        + f"【报告原文（含影像/超声/查体等文字结论，请一并参考）】\n"
          f"{report['parsed_text'][:12000]}\n\n"
          "请输出完整体检解读。"
    )


def _build_qa_payload(state, report, indicators) -> str:
    return (
        f"【指标判读结果】\n{_indicator_lines(indicators) or '（无数值指标）'}\n\n"
        f"【报告原文】\n{report['parsed_text'][:10000]}\n\n"
        f"【用户问题】{state.get('user_input', '')}"
    )


def _deterministic_report_text(state, report, indicators) -> str:
    abnormal = state.get("abnormal") or []
    lines = ["【体检报告解读 · 指标小结】", f"文件：{report['file_name']}（{report['parser']}）",
             f"共抽取指标 {len(indicators)} 项，其中异常 {len(abnormal)} 项。", ""]
    if abnormal:
        lines.append("异常指标（请以医生面诊为准）：")
        for i in abnormal:
            ref = i.get("reference") or f'{i.get("ref_low")}~{i.get("ref_high")}'
            lines.append(f"- {i['name']}：{i['value']} {i.get('unit') or ''}（参考 {ref}）")
    else:
        lines.append("本次抽取的指标未见明确异常。")
    lines += ["", f"用户请求：{state.get('user_input', '整篇解读')}"]
    return "\n".join(lines)

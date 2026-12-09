"""病历质检子图节点。

主链路：意图 → ReAct 调数 → RAG 规范 → 住院聚合 → Planning → 生成 → 报告落库。
"""
import json
import logging
import re

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.memory import history_to_llm_messages
from app.agents.record_qc.prompts import INTENT_HINT, QC_SYSTEM_PROMPT
from app.agents.record_qc.state import QcGraphState
from app.core.config import settings
from app.his.bundle import build_visit_bundle
from app.llm.factory import build_chat_model, extract_json, FINAL_ANSWER_TAG
from app.rag.knowledge_base import SOURCE_LABELS
from app.rag.retriever import QcRuleRetriever
from app.services.qc_report_service import get_rule_maps
from app.services.qc_scoring import score_findings
from app.services.qc_report_service import persist_report

logger = logging.getLogger(__name__)

_retriever = QcRuleRetriever()


async def understand_intent_node(state: QcGraphState) -> dict:
    user_input = state.get("user_input", "")
    llm = build_chat_model(state.get("model_name"), temperature=0)
    if llm is not None:
        try:
            resp = await llm.ainvoke(
                [SystemMessage(content=INTENT_HINT), HumanMessage(content=user_input)]
            )
            intent = (resp.content or "general").strip().lower()
            for known in ("rule_query", "quality_check", "general"):
                if known in intent:
                    return {"intent": known}
        except Exception as exc:  # noqa: BLE001
            logger.warning("意图识别调用失败，降级为关键词: %s", exc)

    if any(k in user_input for k in ("规范", "规定", "条款", "评分", "扣分")):
        intent = "rule_query"
    elif any(k in user_input for k in ("质检", "质控", "病历", "住院", "检查一下", "查房", "病程")):
        intent = "quality_check"
    else:
        intent = "general"
    return {"intent": intent}


async def retrieve_regulations_node(state: QcGraphState) -> dict:
    """RAG 条文召回。

    质检模式采用多路召回：用户问题 + 各质检维度关键词，合并去重，
    保证后续"问题→官方条文"匹配有足够候选覆盖。
    """
    queries = [state.get("user_input", "")]
    if state.get("intent") == "quality_check":
        queries += [
            "入院记录 首次病程 上级查房 时限 单项否决",
            "知情同意书 输血 手术 病危通知 签署",
            "诊断 修正补充 会诊意见执行 病程记录",
            "出院记录 死亡病例讨论 抢救记录 危急值",
        ]
    merged: dict[str, dict] = {}
    for q in queries:
        for r in await _retriever.retrieve(q, top_k=5):
            merged[r["rule_id"]] = r
    # 按相似度排序后取前 16 条
    rules = sorted(merged.values(), key=lambda x: x.get("score", 0), reverse=True)[:16]
    return {"retrieved_rules": rules}


def _guess_visit_no(text: str) -> str | None:
    """从用户输入中正则猜测住院号（HIS visit_no 为 9~10 位数字）。纯函数，不可定义为 async。"""
    m = re.search(r"(?<!\d)(\d{9,10})(?!\d)", text or "")
    return m.group(1) if m else None


async def aggregate_clinical_context_node(state: QcGraphState) -> dict:
    visit_no = (
        state.get("visit_no")
        or state.get("resolved_visit_no")
        or _guess_visit_no(state.get("user_input", ""))
    )
    if not visit_no:
        return {"clinical_scope": None, "qc_bundle": None}

    bundle = await build_visit_bundle(visit_no, include_content=True)
    if bundle is None:
        return {"clinical_scope": {"found": False, "visit_no": visit_no}, "qc_bundle": None}

    v = bundle["visit"]
    scope = {
        "found": True,
        "visit_no": visit_no,
        "patient_name": v["patient_name"],
        "sex": v["sex"],
        "age": v["age"],
        "department": v["department"],
        "admit_time": v["admit_time"],
        "discharge_time": v["discharge_time"],
        "inhospital_status": v["inhospital_status"],
        "attending_doctor": v["attending_doctor"],
        "document_total": bundle["document_total"],
        "core_document_with_content": bundle["core_document_with_content"],
        "category_summary": bundle["category_summary"],
        "finding_count": len(bundle["deadline_findings"]),
    }
    return {"clinical_scope": scope, "qc_bundle": bundle}


async def generate_answer_node(state: QcGraphState) -> dict:
    model_name = state.get("model_name")
    llm = build_chat_model(model_name)
    ep = settings.get_endpoint(model_name)
    used = ep.model if ep else None
    bundle = state.get("qc_bundle")
    history_msgs = history_to_llm_messages(state.get("history_messages") or [])

    semantic_findings: list[dict] = []
    summary: str | None = None

    if llm is not None:
        rule_lines = _format_rule_lines(state.get("retrieved_rules", []))
        if bundle:
            user_content = _build_qc_prompt(state, bundle, rule_lines)
        else:
            react_hint = state.get("react_summary")
            user_content = (
                (f"[信息收集小结] {react_hint}\n\n" if react_hint else "")
                + f"已检索到的规范依据:\n{chr(10).join(rule_lines) or '（暂无）'}\n\n"
                + f"用户请求: {state.get('user_input', '')}"
            )
        messages = [
            SystemMessage(content=QC_SYSTEM_PROMPT),
            *history_msgs[-8:],
            HumanMessage(content=user_content),
        ]
        try:
            resp = await llm.ainvoke(messages, config={"tags": [FINAL_ANSWER_TAG]})
            answer = resp.content

            # 住院质检：结构化抽取 → 官方口径评分 → 评分卡前置
            scored_result = None
            if bundle and state.get("intent") == "quality_check":
                extracted = await _extract_semantic_findings(
                    llm, state, bundle, answer, state.get("retrieved_rules", [])
                )
                semantic_findings = extracted.get("findings", [])
                summary = extracted.get("summary")
                semantic_findings = _sanitize_findings(semantic_findings)

                # 确定性预检 + 语义问题统一评分（官方分值/否决/去重口径）
                unified = [
                    {"source": "deterministic", **f}
                    for f in bundle.get("deadline_findings", [])
                ]
                unified.extend({"source": "llm", **f} for f in semantic_findings)
                weights, vetos = await get_rule_maps()
                scored_result = score_findings(unified, weights, vetos)

                answer = _prepend_scorecard(answer, scored_result)

            return {
                "answer": answer,
                "model_used": used,
                "semantic_findings": semantic_findings,
                "summary": summary,
                "score": scored_result.score if scored_result else None,
                "grade": scored_result.grade if scored_result else None,
                "veto": scored_result.veto if scored_result else None,
                "veto_count": scored_result.veto_count if scored_result else 0,
                "dedup_removed": scored_result.dedup_removed if scored_result else 0,
                "scored_result": scored_result,
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM 生成失败，改用系统确定性结果: %s", exc)

    return {
        "answer": _fallback_answer(state, bundle),
        "model_used": None,
        "semantic_findings": [],
        "summary": None,
    }


async def persist_report_node(state: QcGraphState) -> dict:
    bundle = state.get("qc_bundle")
    if (
        not bundle
        or state.get("intent") != "quality_check"
        or not state.get("answer")
        or state.get("model_used") is None
    ):
        return {"report_id": None}
    try:
        report = await persist_report(
            session_uuid=state.get("session_uuid"),
            bundle=bundle,
            deterministic_findings=bundle.get("deadline_findings", []),
            semantic_findings=state.get("semantic_findings", []),
            summary=state.get("summary"),
            report_md=state["answer"],
            plan=state.get("plan"),
            model_used=state.get("model_used"),
            pre_scored=state.get("scored_result"),
        )
        return {"report_id": report.id, "report_uuid": report.report_uuid,
                "score": float(report.score), "grade": report.grade}
    except Exception as exc:  # noqa: BLE001
        logger.exception("质检报告落库失败")
        return {"report_id": None, "persist_error": str(exc)}


# ------------------------------------------------------------------ 辅助

EXTRACT_SYSTEM_PROMPT = """你是病历质检结果结构化提取器。根据给出的【病例信息】【系统预检】【质检计划】、
【候选评分条文表】和你刚完成的分析，把语义层面发现的问题提取为 JSON。
口径：
- rule_code【必须】从【候选评分条文表】中为每个问题选择最匹配的一条编码（ZJ2021-xx-Rxx），
  逐条比对条文内容后选择；候选表完全没有对应条文时才填 null；
- severity/deduction 以所选条文为准：条文标注"单项否决"→ severity="A" 且 veto=true 且 deduction=10；
  普通扣分条文 → severity 用 "B"(扣≥2分) 或 "C"(扣<2分)，deduction 填条文中的分值（范围取上限）；
- 输入是文书解析纯文本，不含电子签章/手写签名图像，签名缺失/签名人类问题不要提取为 findings（已在待核对事项处理）；
- 同一规则在多处出现只提取一次（不重复扣分）；只提取报告"深度检查"中实际列出的问题，不要新增。
仅输出 JSON 对象：
{
  "summary": "总体结论一句话（含风险等级倾向）",
  "findings": [
    {
      "severity": "A或B或C（A=重度/单项否决风险，B=中度，C=轻度）",
      "rule_code": "对应规范编码，如 WB-010；不确定填 null",
      "dimension": "timeliness/completeness/consistency/consent/format/copy_check/clinical_logic 之一",
      "doc_name": "涉及文书名称",
      "title": "问题标题(20字内)",
      "detail": "问题事实描述(含具体时间/字段/矛盾点)",
      "suggestion": "整改建议",
      "veto": false
    }
  ]
}"""


async def _extract_semantic_findings(
    llm, state: QcGraphState, bundle: dict, analysis_text: str,
    retrieved_rules: list[dict],
) -> dict:
    v = bundle["visit"]
    # 候选评分条文表（让模型做"问题→官方条文"匹配）
    rule_lines = []
    for r in retrieved_rules:
        veto_tag = "【单项否决】" if "单项否决" in (r.get("content") or "") else ""
        rule_lines.append(
            f"- {r.get('rule_id', '').split(':')[1] if ':' in r.get('rule_id', '') else r.get('rule_id')}"
            f"{veto_tag} {r.get('title', '')}：{(r.get('content') or '')[:120]}"
        )
    lines = [
        f"患者 {v['patient_name']} 住院号 {v['visit_no']}；计划维度："
        f"{json.dumps([d.get('name') for d in (state.get('plan') or {}).get('dimensions', [])], ensure_ascii=False)}",
        "【候选评分条文表】\n" + ("\n".join(rule_lines) if rule_lines else "（无候选条文，rule_code 填 null）"),
        f"系统预检：{json.dumps(bundle.get('deadline_findings', []), ensure_ascii=False)[:1200]}",
        "你的分析结论：",
        (analysis_text or "")[:8000],
    ]
    try:
        resp = await llm.ainvoke(
            [
                SystemMessage(content=EXTRACT_SYSTEM_PROMPT),
                HumanMessage(content="\n\n".join(lines)),
            ]
        )
        data = extract_json(resp.content)
        findings = data.get("findings") if isinstance(data, dict) else None
        return {
            "summary": data.get("summary") if isinstance(data, dict) else None,
            "findings": findings if isinstance(findings, list) else [],
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("语义问题结构化抽取失败: %s", exc)
        return {"summary": None, "findings": []}


def _sanitize_findings(findings: list[dict]) -> list[dict]:
    """LLM 抽取结果的确定性闸门：防止误判单项否决导致评级失真。

    1. 涉及"签名/签章/签署栏"的否决项 → 移除（纯文本不含签章事实，归报告"待人工核对"）；
    2. A 级/否决但证据表述为"可能/疑似/也许/无法确认" → 降为 B 级非否决（证据不足）。
    """
    sign_keywords = ("签名", "签章", "签字", "签署栏", "未签")
    hedge_keywords = (
        "可能", "疑似", "也许", "无法确认", "不清楚", "存疑", "似乎",
        "部分雷同", "雷同",  # R46 仅大段/整段复制才构成否决，"雷同"不充分
    )
    kept: list[dict] = []
    for f in findings:
        text = f"{f.get('title', '')}{f.get('detail', '')}"
        is_veto = bool(f.get("veto")) or (f.get("severity") == "A")
        # 1) 签名类否决 → 丢弃（已在正文待核对章节）
        if is_veto and any(k in text for k in sign_keywords):
            logger.info("签名类判定不纳入自动否决: %s", f.get("title"))
            continue
        # 2) 否决/ A 级但措辞不确定 → 降级
        if is_veto and any(k in text for k in hedge_keywords):
            f["veto"] = False
            f["severity"] = "B"
            if float(f.get("deduction") or 10) >= 10:
                f["deduction"] = 2  # 否决降级后按一般 B 级问题处理
            f["detail"] = (f.get("detail") or "") + "（系统注：证据不足以判定单项否决，暂按B级）"
        kept.append(f)
    return kept


def _prepend_scorecard(answer: str, scored) -> str:
    """在报告正文最前面插入系统官方评分卡（评级以系统计算为准）。"""
    veto_text = (
        f"，触发 **{scored.veto_count} 项单项否决**（扣10分不累积）" if scored.veto else ""
    )
    card = (
        "> **【系统评分卡 · 浙江省住院病历质量检查评分表（2021版）】**\n"
        f"> 参考得分：**{scored.score} 分**　评级：**{scored.grade}**{veto_text}　"
        f"缺陷条目：{len(scored.findings)} 条"
        + (f"（重复项合并 {scored.dedup_removed} 条）" if scored.dedup_removed else "")
        + "\n> 评级口径：≥90 甲级 / 80~89.9 乙级 / <80 或单项否决成立为丙级。"
        "下列报告正文的分析供参考，**最终评级以本评分卡为准**。\n\n"
    )
    return card + answer


def _format_rule_lines(rules: list[dict]) -> list[str]:
    return [
        f"[{SOURCE_LABELS.get(r.get('source', ''), r.get('source', ''))}"
        f"｜{r.get('version')}｜{r.get('title')}] {r.get('content')}"
        for r in rules
    ]


def _build_qc_prompt(state: QcGraphState, bundle: dict, rule_lines: list[str]) -> str:
    v = bundle["visit"]
    findings = bundle["deadline_findings"]

    visit_header = (
        f"患者：{v['patient_name']}（{v['sex']}，{v['age']}） 住院号：{v['visit_no']}\n"
        f"科室：{v['department']}  主治：{v['attending_doctor']}\n"
        f"入院：{v['admit_time']}  出院：{v['discharge_time'] or '（未出院）'}\n"
        f"本次住院有效文书 {bundle['document_total']} 份，"
        f"其中核心病历 {bundle['core_document_with_content']} 份；"
        f"类别分布：{json.dumps(bundle['category_summary'], ensure_ascii=False)}"
    )

    findings_text = "（系统未发现确定性时限/完整性问题）"
    if findings:
        lines = []
        for i, f in enumerate(findings, 1):
            rule_part = f"（依据 {f['rule_code']}）" if f.get("rule_code") else ""
            lines.append(f"{i}. [{f['severity']}级][{f['type']}] {f['message']}{rule_part}")
        findings_text = "\n".join(lines)

    plan = state.get("plan") or {}
    plan_text = json.dumps(plan, ensure_ascii=False) if plan else "（默认全维度检查）"

    doc_blocks = []
    for c in bundle["contents"]:
        doc_blocks.append(
            f"----- 文书：{c['doc_name']} | 书写时间：{c['case_time']} | 书写人：{c['author']} -----\n"
            f"{c['content']}"
        )
    docs_text = "\n\n".join(doc_blocks) or "（未取到核心文书正文）"
    if bundle["content_truncated"]:
        docs_text += "\n\n（注：文书正文总量超限，部分文书未纳入，已优先保留入院/病程/查房/出院记录）"

    return (
        f"【住院基本信息】\n{visit_header}\n\n"
        f"【系统确定性预检结论（共{len(findings)}项，请直接采信）】\n{findings_text}\n\n"
        f"【本次质检计划（按病例特征动态生成）】\n{plan_text}\n\n"
        f"【RAG 检索到的规范依据】\n"
        f"{chr(10).join(rule_lines) or '（本次未检索到条文，请依据通用病历规范谨慎作答）'}\n\n"
        f"【本次住院核心文书正文】\n{docs_text}\n\n"
        f"【用户任务】{state.get('user_input', '请对本次住院病历做整体质量检查')}"
    )


def _fallback_answer(state: QcGraphState, bundle: dict | None) -> str:
    scope = state.get("clinical_scope")
    lines = [
        "【病历文书质检 · 系统预检结果】",
        f"已识别意图：{state.get('intent', 'general')}（当前无可用 LLM，返回确定性结果）。",
        "",
        "质检依据（RAG 版本化知识库）：病历书写基本规范 / 浙江省评分表 / 国家电子病历规范 / 院内规则。",
    ]
    if bundle:
        lines += [
            "",
            f"已绑定住院：{bundle['visit']['patient_name']} {bundle['visit']['visit_no']}，"
            f"共 {bundle['document_total']} 份文书，预检发现 {len(bundle['deadline_findings'])} 项：",
        ]
        for f in bundle["deadline_findings"][:15]:
            lines.append(f"- [{f['severity']}] {f['message']}")
    elif scope and scope.get("found") is False:
        lines += ["", f"未找到住院号 {scope.get('visit_no')} 对应的住院记录。"]
    lines += ["", f"你刚才说的是：{state.get('user_input', '')}"]
    return "\n".join(lines)

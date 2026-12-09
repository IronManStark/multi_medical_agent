"""智能问诊子图节点。

链路：
  emergency_gate   确定性红旗安全闸（A 级立即短路；B 级挂强提醒）
  → intake_struct  LLM 急症辅判 + 主诉/病史结构化并入跨轮档案
  → gap_interview  按模板做病史缺口追问（≤3 轮，用户可要求直接出建议）
  → retrieve       疾病语义召回 + 指南召回 + 症状→科室确定性路由
  → assess         LLM 结构化鉴别评估，Python 统一排版（不确诊/不开药）
"""
import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.consultation.prompts import ASSESS_SYSTEM_PROMPT, INTAKE_STRUCT_PROMPT
from app.agents.consultation.state import ConsultGraphState
from app.agents.memory import load_working_state, save_working_state
from app.clinical.knowledge import (
    get_knowledge,
    match_red_flags,
    route_departments,
    select_template_fields,
)
from app.llm.embedder import embedding_ready, get_embedder
from app.llm.factory import build_chat_model, extract_json, FINAL_ANSWER_TAG
from app.rag.clinical_store import ClinDiseaseStore, ClinGuidelineStore

logger = logging.getLogger(__name__)

_disease_store = ClinDiseaseStore()
_guideline_store = ClinGuidelineStore()

MAX_INTERVIEW_ROUNDS = 3
PROFILE_STATE_KEY = "consult_profile"

# 报告流式生成：把结构化评估结果润色为通俗 Markdown 小结（严格保真、不虚构）
ASSESS_REPORT_SYSTEM_PROMPT = (
    "你是资深全科医生的诊前问诊助手，负责把结构化的鉴别评估结果整理成一份"
    "通俗、准确、结构清晰的中文问诊小结。\n"
    "必须严格基于输入的结构化信息排版，不得自行增删疾病、科室、紧急度或建议，"
    "不得虚构任何医学事实；可用连接词与温和语气润色，但关键信息需原样保留。\n"
    "使用 Markdown 输出，依次包含：分诊紧急度、建议就诊科室、可能方向、建议检查、"
    "居家安全处理、何时必须就医，末尾附一句就医免责提示。"
)

SCALAR_FIELDS = (
    "onset", "duration", "severity", "location", "character", "temperature",
    "frequency", "triggers", "relieving", "past_history", "meds",
    "allergy", "special_pop",
)
LIST_FIELDS = ("accompany", "negatives")

FIELD_LABELS = {
    "onset": "起病时间", "duration": "持续时长", "severity": "严重程度",
    "location": "部位", "character": "性质", "temperature": "体温",
    "frequency": "频率/次数", "triggers": "诱因/加重因素",
    "relieving": "缓解因素", "accompany": "伴随症状", "negatives": "阴性症状",
    "past_history": "既往史", "meds": "当前用药", "allergy": "过敏史",
    "special_pop": "年龄性别/孕哺",
}

_SKIP_INTERVIEW_KW = ("直接", "不用问", "别问了", "挂什么科", "看什么科",
                      "什么科", "直接建议", "直接说结论", "快点")


# ---------------------------------------------------------- 安全闸
async def emergency_gate_node(state: ConsultGraphState) -> dict:
    """确定性红旗规则匹配（在 LLM 之前执行，A 级零延迟短路）。

    同时从 Redis 读入跨轮问诊档案，供后续节点使用。
    """
    profile = dict(state.get("profile") or {})
    if state.get("session_uuid") and not profile:
        working = await load_working_state(state["session_uuid"])
        loaded = working.get(PROFILE_STATE_KEY)
        if isinstance(loaded, dict):
            profile = loaded

    kb = await get_knowledge()
    text = f"{profile.get('chief_complaint', '')} {state.get('user_input', '')}"
    hits = match_red_flags(text, kb)
    a_flags, b_flags = [], []
    for rule in hits:
        item = {
            "rule_code": rule.rule_code, "title": rule.title,
            "level": rule.level, "advice": rule.advice, "dept_hint": rule.dept_hint,
        }
        (a_flags if rule.level == "A" else b_flags).append(item)
    return {"profile": profile, "red_flags": a_flags, "b_warnings": b_flags}


# ---------------------------------------------------------- 结构化
async def intake_struct_node(state: ConsultGraphState) -> dict:
    user_input = state.get("user_input", "")
    profile = dict(state.get("profile") or {})
    llm = build_chat_model(state.get("model_name"), temperature=0)

    parsed: dict | None = None
    if llm is not None:
        history_block = _format_history(state.get("history_messages") or [])
        payload = (
            f"【对话历史】\n{history_block}\n\n"
            f"【已采集病史 JSON】\n{json.dumps(profile, ensure_ascii=False)}\n\n"
            f"【用户最新一句话】\n{user_input}\n\n请输出结构化 JSON。"
        )
        try:
            resp = await llm.ainvoke(
                [SystemMessage(content=INTAKE_STRUCT_PROMPT), HumanMessage(content=payload)]
            )
            data = extract_json(resp.content)
            if isinstance(data, dict):
                parsed = data
        except Exception as exc:  # noqa: BLE001
            logger.warning("问诊结构化失败，走轻量兜底: %s", exc)

    llm_emergency = None
    if parsed:
        patch = parsed.get("profile_patch") or {}
        _merge_profile(profile, patch)
        chief = (parsed.get("chief_complaint") or "").strip()
        if chief:
            profile["chief_complaint"] = chief
        if parsed.get("emergency"):
            llm_emergency = {
                "title": "模型识别到潜在急症",
                "advice": (parsed.get("emergency_reason") or "").strip()
                          or "你的描述存在需要紧急评估的信号，请立即线下就医。",
            }
    else:
        # 兜底：首句作为主诉，不再做精细抽取（后续靠模板追问补齐）
        profile.setdefault("chief_complaint", user_input[:40])

    if state.get("session_uuid"):
        await save_working_state(state["session_uuid"], {PROFILE_STATE_KEY: profile})

    return {
        "profile": profile,
        "llm_emergency": llm_emergency,
        "skip_interview": any(k in user_input for k in _SKIP_INTERVIEW_KW),
    }


def _merge_profile(profile: dict, patch: dict) -> None:
    for key in SCALAR_FIELDS:
        value = (patch.get(key) or "").strip()
        if value:
            profile[key] = value
    for key in LIST_FIELDS:
        value = patch.get(key) or []
        if not isinstance(value, list):
            value = [str(value)]
        existing = profile.get(key) or []
        for item in value:
            item = str(item).strip()
            if item and item not in existing:
                existing.append(item)
        if existing:
            profile[key] = existing


def _format_history(history: list[dict]) -> str:
    if not history:
        return "（无）"
    return "\n".join(
        f"{'用户' if m['role'] == 'user' else '助手'}：{m['content'][:200]}"
        for m in history[-6:]
    )


# ---------------------------------------------------------- 缺口追问
async def gap_interview_node(state: ConsultGraphState) -> dict:
    profile = dict(state.get("profile") or {})

    # 急症信号（确定性 A 或 LLM 辅判）不在本节点处理，由条件边短路
    if state.get("red_flags") or state.get("llm_emergency"):
        return {"consult_stage": "emergency"}

    kb = await get_knowledge()
    chief = profile.get("chief_complaint") or state.get("user_input", "")
    fields = select_template_fields(chief, kb)

    missing = [f for f in fields if f.required and not _field_filled(profile, f.field_code)]
    ask_count = int(profile.get("_ask_count", 0))

    if state.get("skip_interview") or ask_count >= MAX_INTERVIEW_ROUNDS or not missing:
        profile["_ask_count"] = ask_count
        if state.get("session_uuid"):
            await save_working_state(state["session_uuid"], {PROFILE_STATE_KEY: profile})
        return {"profile": profile, "consult_stage": "assessment",
                "follow_up_question": None}

    # 每轮最多问 2 个缺口，优先模板排序靠前的关键字段
    ask_fields = missing[:2]
    profile["_ask_count"] = ask_count + 1
    if state.get("session_uuid"):
        await save_working_state(state["session_uuid"], {PROFILE_STATE_KEY: profile})

    question = _compose_question(ask_fields)
    return {
        "profile": profile,
        "consult_stage": "followup",
        "follow_up_question": question,
    }


def _field_filled(profile: dict, field_code: str) -> bool:
    if field_code in LIST_FIELDS:
        return bool(profile.get(field_code))
    return bool(str(profile.get(field_code) or "").strip())


def _compose_question(ask_fields) -> str:
    if len(ask_fields) == 1:
        return ask_fields[0].ask_prompt
    return "为了更准确判断，再补充两个信息：\n" + "\n".join(
        f"{i}. {f.ask_prompt}" for i, f in enumerate(ask_fields, 1)
    )


async def followup_reply_node(state: ConsultGraphState) -> dict:
    profile = state.get("profile") or {}
    known = _profile_known_lines(profile)
    head = "好的，我先记下你说的情况。" if known else "你好，我是智能问诊助手。"
    known_block = ""
    if known:
        known_block = "\n<small>已了解：" + "；".join(known[:5]) + "</small>"
    return {
        "answer": f"{head}{known_block}\n\n**{state.get('follow_up_question', '')}**\n\n"
                  "（如信息不方便提供，可回复「直接给建议」，我会基于现有情况做分诊参考。）",
        "model_used": None,
        "consult_stage": "followup",
        "follow_up_question": state.get("follow_up_question"),
        "urgency": None,
        "departments": [],
        "differential": [],
        "profile_summary": _profile_summary(profile),
    }


# ---------------------------------------------------------- 知识检索
async def retrieve_knowledge_node(state: ConsultGraphState) -> dict:
    profile = state.get("profile") or {}
    chief = profile.get("chief_complaint") or state.get("user_input", "")
    query_parts = [chief]
    for key in ("location", "character", "accompany"):
        val = profile.get(key)
        if isinstance(val, list):
            query_parts.extend(val[:4])
        elif val:
            query_parts.append(str(val))
    query = " ".join(str(q) for q in query_parts if q)[:300]

    disease_hits: list[dict] = []
    guideline_hits: list[dict] = []
    if embedding_ready():
        try:
            embedder = get_embedder()
            dq, gq = await embedder.embed_texts([query, query])
            disease_hits = _disease_store.search(dq, top_k=6, score_floor=0.4)
            guideline_hits = _guideline_store.search(gq, top_k=3, score_floor=0.42)
        except Exception as exc:  # noqa: BLE001
            logger.warning("问诊知识检索失败，降级为空召回: %s", exc)

    kb = await get_knowledge()
    routed = route_departments(query, kb, top_k=3)
    departments = []
    for r in routed:
        departments.append({
            "dept_code": r["dept_code"],
            "name": kb.dept_name(r["dept_code"]) or r["dept_code"],
            "reason": f"主诉涉及「{r['matched']}」",
        })

    # 用全档案再扫一次红旗（B 级补充；A 级在安全闸已拦截）
    whole_text = _profile_plain_text(profile)
    b_flags = list(state.get("b_warnings") or [])
    b_codes = {w["rule_code"] for w in b_flags}
    for rule in match_red_flags(whole_text, kb):
        if rule.level == "B" and rule.rule_code not in b_codes:
            b_flags.append({
                "rule_code": rule.rule_code, "title": rule.title, "level": "B",
                "advice": rule.advice, "dept_hint": rule.dept_hint,
            })

    return {
        "disease_hits": disease_hits,
        "guideline_hits": guideline_hits,
        "routed_departments": departments,
        "b_warnings": b_flags,
    }


# ---------------------------------------------------------- 鉴别评估
async def assess_node(state: ConsultGraphState) -> dict:
    model_name = state.get("model_name")
    llm = build_chat_model(model_name)
    from app.core.config import settings
    ep = settings.get_endpoint(model_name)
    used = ep.model if ep else None

    profile = state.get("profile") or {}
    routed = state.get("routed_departments") or []
    disease_hits = state.get("disease_hits") or []
    guideline_hits = state.get("guideline_hits") or []
    b_warnings = state.get("b_warnings") or []

    assessment = _fallback_assessment(routed, disease_hits)

    if llm is not None:
        knowledge_block = _build_knowledge_block(routed, disease_hits, guideline_hits)
        profile_block = json.dumps(
            {k: v for k, v in profile.items() if not k.startswith("_") and v},
            ensure_ascii=False,
        )
        payload = (
            f"【结构化病史】\n{profile_block}\n\n"
            f"{knowledge_block}\n\n"
            f"【用户原话】{state.get('user_input', '')}\n\n"
            "请输出鉴别评估与分诊 JSON。"
        )
        try:
            resp = await llm.ainvoke(
                [SystemMessage(content=ASSESS_SYSTEM_PROMPT), HumanMessage(content=payload)]
            )
            data = extract_json(resp.content)
            if isinstance(data, dict) and data.get("urgency") in (
                "emergency", "urgent", "outpatient", "observe"
            ):
                assessment = _sanitize_assessment(data, routed)
        except Exception as exc:  # noqa: BLE001
            logger.warning("鉴别评估结构化生成失败，使用降级排版: %s", exc)

    # B 级高危警示：从紧原则抬升紧急度
    if b_warnings and assessment["urgency"] in ("outpatient", "observe"):
        assessment["urgency"] = "urgent"
        assessment["urgency_reason"] = (
            (assessment.get("urgency_reason") or "") + " 存在高危警示信号，建议尽快就医评估。"
        ).strip()

    answer = _render_assessment(assessment, profile, routed, disease_hits, b_warnings)
    # 报告流式生成：让 LLM 基于结构化结果润色为 Markdown（带 final_answer tag 供编排器流式推送）
    if llm is not None:
        try:
            report_payload = _build_report_payload(assessment, routed, b_warnings)
            parts: list[str] = []
            async for chunk in llm.astream(
                [SystemMessage(content=ASSESS_REPORT_SYSTEM_PROMPT),
                 HumanMessage(content=report_payload)],
                config={"tags": [FINAL_ANSWER_TAG]},
            ):
                if getattr(chunk, "content", ""):
                    parts.append(chunk.content)
            if parts:
                answer = "".join(parts)
        except Exception as exc:  # noqa: BLE001
            logger.warning("报告流式生成失败，使用确定性排版: %s", exc)

    return {
        "answer": answer, "model_used": used, "assessment": assessment,
        "consult_stage": "assessment",
        "urgency": assessment.get("urgency"),
        "departments": [
            {"name": name} for name in (assessment.get("departments") or []) if name
        ],
        "differential": assessment.get("differential") or [],
        "profile_summary": _profile_summary(profile),
    }


# ---------------------------------------------------------- 急症建议（确定性）
async def emergency_advice_node(state: ConsultGraphState) -> dict:
    red_flags = state.get("red_flags") or []
    llm_emergency = state.get("llm_emergency")
    if not red_flags and llm_emergency:
        red_flags = [{
            "rule_code": "LLM-AID", "title": llm_emergency.get("title", "潜在急症"),
            "level": "A", "advice": llm_emergency.get("advice", ""),
            "dept_hint": "急诊",
        }]

    blocks = [
        "## 🚨 急症安全提醒",
        "根据你的描述，存在需要**立即就医评估**的信号：",
        "",
    ]
    for i, rf in enumerate(red_flags, 1):
        blocks.append(f"**{i}. {rf['title']}**")
        if rf.get("advice"):
            blocks.append(f">{rf['advice']}")
        if rf.get("dept_hint"):
            blocks.append(f"建议去向：**{rf['dept_hint']}**")
        blocks.append("")
    blocks.append(
        "**请立即拨打 120 或由家属陪同前往最近的急诊，不要自行驾车。**\n\n"
        "我不能替代医生面诊，以上为安全提示，请以急诊医生评估为准。"
    )
    return {"answer": "\n".join(blocks), "model_used": None,
            "consult_stage": "emergency",
            "urgency": "emergency",
            "departments": [{"name": rf.get("dept_hint") or "急诊"} for rf in red_flags],
            "differential": [],
            "red_flags": red_flags,
            "profile_summary": _profile_summary(state.get("profile") or {})}


# ------------------------------------------------------------------ 排版/兜底
URGENCY_META = {
    "emergency": ("🚨 立即急诊", "danger"),
    "urgent": ("⏰ 24 小时内尽快就医", "warning"),
    "outpatient": ("📋 建议门诊评估", "primary"),
    "observe": ("🏠 可先居家观察", "info"),
}


def _sanitize_assessment(data: dict, routed: list[dict]) -> dict:
    diffs = []
    for d in (data.get("differential") or [])[:4]:
        if not isinstance(d, dict) or not d.get("disease"):
            continue
        diffs.append({
            "disease": str(d["disease"])[:40],
            "likelihood": d.get("likelihood") if d.get("likelihood") in
            ("较可能", "可能", "需排除") else "可能",
            "basis": str(d.get("basis") or "")[:160],
            "dept": str(d.get("dept") or "")[:32],
        })
    departments = [r["name"] for r in routed]
    for name in (data.get("departments") or []):
        name = str(name).strip()
        if name and name not in departments:
            departments.append(name)
    return {
        "urgency": data["urgency"],
        "urgency_reason": str(data.get("urgency_reason") or "")[:200],
        "differential": diffs,
        "exam_directions": [str(x)[:120] for x in (data.get("exam_directions") or [])][:4],
        "non_drug_advice": [str(x)[:160] for x in (data.get("non_drug_advice") or [])][:5],
        "when_to_see_doctor": str(data.get("when_to_see_doctor") or "")[:400],
        "departments": departments[:4],
    }


def _fallback_assessment(routed: list[dict], disease_hits: list[dict]) -> dict:
    return {
        "urgency": "outpatient" if routed else "observe",
        "urgency_reason": "当前无可用大模型，按症状规则给出分诊参考。",
        "differential": [
            {"disease": h["name"], "likelihood": "可能",
             "basis": f"症状与该病典型表现语义相关（相关度 {h['score']:.2f}）",
             "dept": h.get("dept_name") or ""}
            for h in disease_hits[:3]
        ],
        "exam_directions": [],
        "non_drug_advice": ["注意休息、适量饮水、清淡饮食，持续观察症状变化。"],
        "when_to_see_doctor": "症状加重、持续不缓解或出现红旗表现时及时就医。",
        "departments": [r["name"] for r in routed][:4],
    }


def _build_knowledge_block(routed, disease_hits, guideline_hits) -> str:
    lines = ["【确定性科室路由（应优先采信）】"]
    lines += [f"- {r['name']}（{r['reason']}）" for r in routed] or ["- （无明确路由，可兜底内科全科）"]
    lines.append("\n【知识库疾病资料】（仅可在此范围内做鉴别）")
    if disease_hits:
        for h in disease_hits:
            lines.append(
                f"- {h['name']}（科室：{h.get('dept_name') or '未标注'}，"
                f"相关度 {h['score']:.2f}）：{h.get('symptom_text', '')[:200]}"
            )
    else:
        lines.append("- （无高相关疾病候选，differential 最多给 2 个面诊排除方向）")
    if guideline_hits:
        lines.append("\n【指南/科普依据】")
        for h in guideline_hits[:3]:
            lines.append(f"- [{h['title']}｜{h['section']}] {h['content'][:260]}")
    return "\n".join(lines)


def _render_assessment(assessment, profile, routed, disease_hits, b_warnings) -> str:
    label, _ = URGENCY_META.get(assessment["urgency"], URGENCY_META["outpatient"])
    lines = [
        "## 智能问诊小结",
        f"**分诊紧急度：{label}**",
    ]
    if assessment.get("urgency_reason"):
        lines.append(f"\n{assessment['urgency_reason']}")

    depts = assessment.get("departments") or [r["name"] for r in routed]
    if depts:
        lines.append("\n**建议就诊科室：**" + "、".join(f"`{d}`" for d in depts if d))

    if b_warnings:
        lines.append("\n### ⚠️ 高危提醒")
        for w in b_warnings:
            lines.append(f"- **{w['title']}**：{w['advice']}")
            if w.get("dept_hint"):
                lines.append(f"  - 建议去向：{w['dept_hint']}")

    diffs = assessment.get("differential") or []
    if diffs:
        lines.append("\n### 可能的方向（不能替代医生诊断）")
        for d in diffs:
            dept_part = f"，建议科室：{d['dept']}" if d.get("dept") else ""
            lines.append(f"- **{d['disease']}**（{d['likelihood']}{dept_part}）：{d['basis']}")

    exams = assessment.get("exam_directions") or []
    if exams:
        lines.append("\n### 建议检查方向")
        lines += [f"- {x}" for x in exams]

    advice = assessment.get("non_drug_advice") or []
    if advice:
        lines.append("\n### 居家可做的安全处理")
        lines += [f"- {x}" for x in advice]

    when = assessment.get("when_to_see_doctor")
    if when:
        lines.append(f"\n**何时必须就医：** {when}")

    lines.append(
        "\n---\n<small>以上为诊前智能问诊参考，可能方向不等于确诊，"
        "具体诊断与用药需由医生面诊后决定；如出现胸痛、呼吸困难、意识改变、"
        "活动性出血等急症信号，请立即拨打 120。</small>"
    )
    return "\n".join(lines)


def _build_report_payload(assessment: dict, routed: list[dict], b_warnings: list[dict]) -> str:
    """把结构化评估结果拼成报告生成的输入文本（严格保真）。"""
    label, _ = URGENCY_META.get(assessment["urgency"], URGENCY_META["outpatient"])
    lines = [f"分诊紧急度：{label}"]
    if assessment.get("urgency_reason"):
        lines.append(f"紧急度说明：{assessment['urgency_reason']}")
    depts = assessment.get("departments") or [r["name"] for r in routed]
    if depts:
        lines.append(f"建议就诊科室：{'、'.join(str(d) for d in depts if d)}")
    if b_warnings:
        lines.append("高危提醒：")
        for w in b_warnings:
            lines.append(f"- {w['title']}：{w['advice']}")
    if assessment.get("differential"):
        lines.append("可能方向：")
        for d in assessment["differential"]:
            lines.append(f"- {d['disease']}（{d['likelihood']}）：{d.get('basis', '')}")
    if assessment.get("exam_directions"):
        lines.append("建议检查：")
        lines += [f"- {x}" for x in assessment["exam_directions"]]
    if assessment.get("non_drug_advice"):
        lines.append("居家安全处理：")
        lines += [f"- {x}" for x in assessment["non_drug_advice"]]
    if assessment.get("when_to_see_doctor"):
        lines.append(f"何时必须就医：{assessment['when_to_see_doctor']}")
    return "\n".join(lines)


def _profile_known_lines(profile: dict) -> list[str]:
    out = []
    chief = profile.get("chief_complaint")
    if chief:
        out.append(f"主诉 {chief}")
    for code in SCALAR_FIELDS:
        val = profile.get(code)
        if val:
            out.append(f"{FIELD_LABELS[code]} {val}")
    for code in LIST_FIELDS:
        val = profile.get(code)
        if val:
            out.append(f"{FIELD_LABELS[code]} {'、'.join(val[:4])}")
    return out


def _profile_summary(profile: dict) -> list[dict]:
    """前端采集进度卡片使用的结构化已采字段。"""
    items: list[dict] = []
    chief = profile.get("chief_complaint")
    if chief:
        items.append({"field": "chief_complaint", "label": "主诉", "value": chief})
    for code in SCALAR_FIELDS:
        val = profile.get(code)
        if val:
            items.append({"field": code, "label": FIELD_LABELS[code], "value": str(val)})
    for code in LIST_FIELDS:
        val = profile.get(code)
        if val:
            items.append({
                "field": code, "label": FIELD_LABELS[code],
                "value": "、".join(str(x) for x in val[:5]),
            })
    return items


def _profile_plain_text(profile: dict) -> str:
    """供红旗扫描的档案文本。

    negatives 为患者明确否认的症状，直接排除——结构化后"阴性症状：便血"会丢失
    否定语境，若纳入反而误报红旗。
    """
    parts = [profile.get("chief_complaint", "")]
    for code in SCALAR_FIELDS:
        val = profile.get(code)
        if val:
            parts.append(f"{FIELD_LABELS[code]} {val}")
    val = profile.get("accompany")
    if val:
        parts.append(f"{FIELD_LABELS['accompany']} {'、'.join(val[:6])}")
    return " ".join(str(p) for p in parts if p)

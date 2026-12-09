"""用药咨询子图节点。

主链路：
  parse_consult_intent   大模型结构化意图识别 + 药品/疾病实体抽取（含多轮指代消解）
    → retrieve_medicine  药名确定性解析(通用名/商品名) + 疾病语义向量召回 + 说明书回表
    → compose_reply      基于说明书资料生成回答（无资料不编造）
"""
import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.medication.prompts import (
    MED_ANSWER_SYSTEM_PROMPT,
    MED_FOCUS_HINT,
    MED_INTENT_PROMPT,
)
from app.agents.medication.state import MedGraphState
from app.agents.memory import history_to_llm_messages, load_working_state, save_working_state
from app.llm.embedder import embedding_ready, get_embedder
from app.llm.factory import build_chat_model, extract_json, FINAL_ANSWER_TAG
from app.medicine.repository import MedicineLeafletRepository
from app.medicine.sections import (
    FOCUS_SECTIONS,
    SECTION_LABEL,
    has_answerable_content,
)
from app.rag.medicine_store import MedicineSemanticStore

logger = logging.getLogger(__name__)

_repo = MedicineLeafletRepository()
_store = MedicineSemanticStore()

VALID_INTENTS = {"medicine_usage", "medicine_detail", "disease_medicine", "general"}
VALID_FOCUS = set(MED_FOCUS_HINT.keys())

# 已知药品咨询：每药最多回表档案数 / 单次回答档案上限
_PER_NAME_LIMIT = 2
_PROFILE_CAP = 4
# 疾病问药：召回候选与最终入上下文上限
_DISEASE_RECALL = 8
_DISEASE_PROFILE_CAP = 5

_CONTEXT_SECTION_CAP = 1400      # 已知药模式单段最大字符
_DISEASE_SECTION_CAP = 500       # 疾病问药模式单段最大字符


# ------------------------------------------------------------- 节点 1：意图
async def parse_consult_intent_node(state: MedGraphState) -> dict:
    user_input = state.get("user_input", "")
    history = state.get("history_messages") or []
    llm = build_chat_model(state.get("model_name"), temperature=0)

    parsed: dict | None = None
    if llm is not None:
        history_block = _format_history_block(history)
        prompt_payload = (
            f"【对话历史】\n{history_block}\n\n"
            f"【用户最新一句话】\n{user_input}\n\n"
            "请输出意图解析 JSON。"
        )
        try:
            resp = await llm.ainvoke(
                [SystemMessage(content=MED_INTENT_PROMPT), HumanMessage(content=prompt_payload)]
            )
            data = extract_json(resp.content)
            if isinstance(data, dict) and data.get("intent") in VALID_INTENTS:
                parsed = {
                    "intent": data["intent"],
                    "medicines": [
                        str(m).strip() for m in (data.get("medicines") or []) if str(m).strip()
                    ][:4],
                    "disease": (str(data["disease"]).strip() if data.get("disease") else None),
                    "focus": data.get("focus") if data.get("focus") in VALID_FOCUS else "general",
                }
        except Exception as exc:  # noqa: BLE001
            logger.warning("用药意图解析失败，降级关键词: %s", exc)

    if parsed is None:
        parsed = _keyword_fallback(user_input)

    # 药品实体缺省时，沿用上一轮讨论的药品（多轮追问兜底，与 LLM 指代消解互为保险）
    if parsed["intent"] in ("medicine_usage", "medicine_detail") and not parsed["medicines"]:
        working = await load_working_state(state.get("session_uuid") or "")
        last_meds = working.get("last_medicines") or []
        if last_meds:
            parsed["medicines"] = last_meds[:4]

    return {
        "intent": parsed["intent"],
        "medicines": parsed["medicines"],
        "disease": parsed["disease"],
        "focus": parsed["focus"],
        "parse_confident": parsed is not None,
        "retrieval_notes": [],
    }


def _format_history_block(history: list[dict]) -> str:
    if not history:
        return "（无）"
    lines = []
    for item in history[-6:]:
        role = "用户" if item["role"] == "user" else "助手"
        lines.append(f"{role}：{item['content'][:300]}")
    return "\n".join(lines)


def _keyword_fallback(text: str) -> dict:
    """LLM 不可用时的确定性兜底：关键词判意图，实体留给检索节点做语义猜测。"""
    disease_kw = ("吃什么药", "用什么药", "买点什么药", "买什么药", "推荐药", "什么药好",
                  "什么药能治", "可以用哪些药", "用啥药", "用什么治疗")
    usage_kw = ("怎么吃", "怎么用", "用量", "剂量", "一天几次", "一次吃", "饭前", "饭后",
                "空腹", "疗程", "吃多少", "多久一次", "外用", "注射")
    detail_kw = ("副作用", "不良反应", "禁忌", "注意事项", "相互作用", "一起吃", "能不能同",
                 "过敏", "成分", "多少钱", "价格", "医保", "贮藏", "怎么保存", "有效期")
    if any(k in text for k in disease_kw):
        return {"intent": "disease_medicine", "medicines": [],
                "disease": text[:60], "focus": "indications"}
    if any(k in text for k in usage_kw):
        return {"intent": "medicine_usage", "medicines": [],
                "disease": None, "focus": "dosage"}
    if any(k in text for k in detail_kw):
        focus = "general"
        for f, kws in (
            ("adverse", ("副作用", "不良反应")),
            ("contraindication", ("禁忌",)),
            ("interaction", ("相互作用", "一起吃", "能不能同")),
            ("price", ("多少钱", "价格", "医保")),
            ("caution", ("注意事项",)),
        ):
            if any(k in text for k in kws):
                focus = f
                break
        return {"intent": "medicine_detail", "medicines": [],
                "disease": None, "focus": focus}
    return {"intent": "general", "medicines": [], "disease": None, "focus": "general"}


# ------------------------------------------------------------- 节点 2：检索
async def retrieve_medicine_node(state: MedGraphState) -> dict:
    intent = state.get("intent", "general")
    notes: list[str] = []

    if intent in ("medicine_usage", "medicine_detail"):
        resolved = await _resolve_named_medicines(
            state.get("medicines", []),
            state.get("user_input", ""),
            intent,
            state.get("focus", "general"),
            notes,
        )
        if state.get("session_uuid") and resolved:
            await save_working_state(
                state["session_uuid"],
                {"last_medicines": [r["medicine"] for r in resolved[:4]]},
            )
        return {
            "resolved_medicines": resolved,
            "disease_candidates": [],
            "retrieval_notes": notes,
        }

    if intent == "disease_medicine":
        candidates = await _recall_by_disease(
            state.get("disease") or state.get("user_input", "")
        )
        if state.get("session_uuid"):
            await save_working_state(
                state["session_uuid"],
                {"last_disease": state.get("disease") or state.get("user_input", "")[:60]},
            )
        if not candidates:
            notes.append("按疾病/症状未召回到明确匹配的药品，建议引导用户补充具体疾病名称或症状。")
        return {
            "resolved_medicines": [],
            "disease_candidates": candidates,
            "retrieval_notes": notes,
        }

    return {"resolved_medicines": [], "disease_candidates": [], "retrieval_notes": notes}


async def _resolve_named_medicines(
    names: list[str], raw_input: str, intent: str, focus: str, notes: list[str]
) -> list[dict]:
    """指定药品：名称解析 → 去重 → 按焦点段落回表。"""
    located: list[dict] = []
    seen: set[str] = set()

    async def add_candidates(cands: list[dict], cap: int) -> None:
        for c in cands[:cap]:
            if c["entity_id"] not in seen:
                seen.add(c["entity_id"])
                located.append(c)

    for name in names:
        cands = await _repo.locate_entities(name, limit=_PER_NAME_LIMIT)
        if cands:
            tight = [c for c in cands if c["match"] in ("exact", "alias")]
            await add_candidates(tight or cands, _PER_NAME_LIMIT)

    # 名称解析全落空：向量语义召回兜底（口语名/错别字/只有剂型简称）
    if not located and embedding_ready():
        try:
            vector = await get_embedder().aembed_query(raw_input)
            hits = _store.semantic_search(vector, top_k=3, score_floor=0.45)
            if hits:
                notes.append("未找到药品名精确匹配，已按语义给出最相近的药品，请在回答开头提示用户核对药名。")
                for h in hits:
                    if h["entity_id"] not in seen:
                        seen.add(h["entity_id"])
                        located.append(
                            {"entity_id": h["entity_id"], "medicine": h["medicine"],
                             "match": "semantic", "score": h["score"]}
                        )
        except Exception as exc:  # noqa: BLE001
            logger.warning("药名语义兜底失败: %s", exc)

    # 关键词兜底时药名为空：把整句当检索串尝试一次
    if not located and not names and embedding_ready():
        try:
            vector = await get_embedder().aembed_query(raw_input)
            hits = _store.semantic_search(vector, top_k=3, score_floor=0.5)
            for h in hits:
                seen.add(h["entity_id"])
                located.append(
                    {"entity_id": h["entity_id"], "medicine": h["medicine"],
                     "match": "semantic_guess", "score": h["score"]}
                )
            if located:
                notes.append("未能从提问中确认具体药品，以下为语义猜测结果，回答前必须先请用户确认药品名称。")
        except Exception as exc:  # noqa: BLE001
            logger.warning("药名猜测失败: %s", exc)

    if not located:
        notes.append(f"未能在药品知识库中定位到：{'、'.join(names) if names else raw_input[:30]}")
        return []

    located = located[:_PROFILE_CAP]
    # 按咨询焦点收敛回表段落：用法意图取 dosage 口径，其余按 detail 的具体焦点
    focus_key = "dosage" if intent == "medicine_usage" else focus
    focus_sections = FOCUS_SECTIONS.get(focus_key, FOCUS_SECTIONS["general"])

    async def profiles_of(cands: list[dict]) -> list[dict]:
        leaflets = await _repo.load_leaflets(
            [c["entity_id"] for c in cands], section_whitelist=focus_sections
        )
        by_id = {p["entity_id"]: p for p in leaflets}
        return [
            {**c, "profile": by_id[c["entity_id"]]}
            for c in cands
            if by_id.get(c["entity_id"]) and has_answerable_content(by_id[c["entity_id"]])
        ]

    resolved = await profiles_of(located)

    # 首轮命中的全是类目骨架（如用户只说"阿莫西林"而库内仅剂型品规有正文）：
    # 用 content_only 重新解析，改取同成分有说明书正文的品规
    if not resolved and names:
        retry_cands: list[dict] = []
        retry_seen: set[str] = set()
        for name in names:
            for c in await _repo.locate_entities(
                name, limit=_PER_NAME_LIMIT, content_only=True
            ):
                if c["entity_id"] not in retry_seen:
                    retry_seen.add(c["entity_id"])
                    retry_cands.append(c)
        retry_cands = retry_cands[:_PROFILE_CAP]
        resolved = await profiles_of(retry_cands)
        if resolved:
            labels = "、".join(dict.fromkeys(r["medicine"] for r in resolved))
            notes.append(
                f"未收录用户所说名称的说明书正文，已按同成分/相近品规检索到：{labels}，"
                "回答开头请说明实际匹配的药品名，剂型剂量以该药说明书为准。"
            )

    # 精确命中的药品只是类目骨架（知识库无说明书正文）：提示不让模型编造
    if not resolved and any(c["match"] == "exact" for c in located):
        skeleton = next(c for c in located if c["match"] == "exact")
        notes.append(
            f"知识库中「{skeleton['medicine']}」仅有分类信息、无说明书正文，"
            "请明确告知用户暂无该药详细资料，不要编造用法用量。"
        )
    return resolved


async def _recall_by_disease(disease_text: str) -> list[dict]:
    """疾病/症状 → 药品：多查询向量召回融合，回表取适应症/用法要点/禁忌。

    单一疾病短查询的嵌入不稳定（同一疾病不同问法候选波动大），
    用「疾病原名 / 治疗用药 / 根除治疗适应症」三路查询并行嵌入，
    按 entity_id 取最高分融合，扩大对症药品覆盖。
    """
    if not disease_text or not embedding_ready():
        return []
    queries = [
        disease_text,
        f"{disease_text} 用什么药治疗",
        f"{disease_text} 适应病症 用药",
    ]
    try:
        embedder = get_embedder()
        vectors = await embedder.embed_texts(queries)
    except Exception as exc:  # noqa: BLE001
        logger.warning("疾病向量化失败: %s", exc)
        return []

    fused: dict[str, dict] = {}
    per_query_k = max(_DISEASE_RECALL, 8)
    for vector in vectors:
        for hit in _store.semantic_search(vector, top_k=per_query_k, score_floor=0.35):
            cur = fused.get(hit["entity_id"])
            if cur is None or hit["score"] > cur["score"]:
                fused[hit["entity_id"]] = hit
    hits = sorted(fused.values(), key=lambda h: -h["score"])[:_DISEASE_PROFILE_CAP]
    if not hits:
        return []
    leaflets = await _repo.load_leaflets(
        [h["entity_id"] for h in hits],
        section_whitelist=["trade_names", "drug_type", "category_path", "intro",
                           "indications", "dosage", "contraindication", "rx_type"],
    )
    by_id = {p["entity_id"]: p for p in leaflets}
    out = []
    for h in hits:
        profile = by_id.get(h["entity_id"])
        if profile and (profile["sections"].get("indications") or profile["sections"].get("intro")):
            out.append({**h, "profile": profile})
    return out


# ------------------------------------------------------------- 节点 3：生成
async def compose_reply_node(state: MedGraphState) -> dict:
    model_name = state.get("model_name")
    llm = build_chat_model(model_name)
    from app.core.config import settings
    ep = settings.get_endpoint(model_name)
    used = ep.model if ep else None

    intent = state.get("intent", "general")
    context_block, refs = _build_context_block(state)

    if llm is None:
        return {
            "answer": _deterministic_fallback(state, context_block),
            "model_used": None,
            "medicine_refs": refs,
        }

    history_msgs = history_to_llm_messages(state.get("history_messages") or [])
    task_lines = [
        f"用户问题：{state.get('user_input', '')}",
        f"识别意图：{intent}",
    ]
    if state.get("medicines"):
        task_lines.append(f"用户提及药品：{'、'.join(state['medicines'])}")
    if state.get("disease"):
        task_lines.append(f"疾病/症状：{state['disease']}")
    task_lines.append(MED_FOCUS_HINT.get(state.get("focus", "general"), ""))
    for note in state.get("retrieval_notes", []):
        task_lines.append(f"检索提示：{note}")

    messages = [
        SystemMessage(content=MED_ANSWER_SYSTEM_PROMPT),
        *history_msgs[-6:],
        HumanMessage(content=f"{context_block}\n\n【任务】\n" + "\n".join(task_lines)),
    ]
    try:
        resp = await llm.ainvoke(messages, config={"tags": [FINAL_ANSWER_TAG]})
        return {"answer": resp.content, "model_used": used, "medicine_refs": refs}
    except Exception as exc:  # noqa: BLE001
        logger.warning("用药回答生成失败: %s", exc)
        return {
            "answer": _deterministic_fallback(state, context_block),
            "model_used": None,
            "medicine_refs": refs,
        }


def _build_context_block(state: MedGraphState) -> tuple[str, list[dict]]:
    intent = state.get("intent", "general")
    refs: list[dict] = []

    if state.get("resolved_medicines"):
        cap = _CONTEXT_SECTION_CAP
        blocks = []
        for idx, item in enumerate(state["resolved_medicines"], 1):
            profile = item["profile"]
            refs.append({
                "entity_id": item["entity_id"],
                "medicine": item["medicine"],
                "match": item.get("match"),
            })
            blocks.append(_render_profile(idx, profile, cap))
        return "【药品说明书资料】\n" + "\n\n".join(blocks), refs

    if state.get("disease_candidates"):
        blocks = []
        for idx, item in enumerate(state["disease_candidates"], 1):
            profile = item["profile"]
            refs.append({
                "entity_id": item["entity_id"],
                "medicine": item["medicine"],
                "score": round(item.get("score", 0), 3),
            })
            blocks.append(_render_profile(idx, profile, _DISEASE_SECTION_CAP))
        head = "【按疾病/症状召回的候选药品说明书资料】（按语义相关度排序）\n"
        return head + "\n\n".join(blocks), refs

    notes = state.get("retrieval_notes") or []
    note_text = ("\n".join(f"- {n}" for n in notes) + "\n") if notes else ""
    return f"【药品说明书资料】\n（本次未检索到任何药品资料）\n{note_text}", refs


def _render_profile(idx: int, profile: dict, section_cap: int) -> str:
    sections = profile["sections"]
    head = f"### 药品{idx}：{profile['medicine']}"
    alias = profile.get("aliases") or []
    if alias:
        head += f"（商品名/别名：{'、'.join(alias[:8])}）"
    lines = [head]
    category = sections.get("category_path") or sections.get("drug_type")
    if category:
        lines.append(f"- 药品分类：{category[:120]}")
    if sections.get("rx_type"):
        lines.append(f"- 处方类型：{sections['rx_type'][:60]}")
    for code, text_value in sections.items():
        if code in ("trade_names", "category_path", "drug_type", "rx_type"):
            continue
        label = SECTION_LABEL.get(code, code)
        lines.append(f"【{label}】\n{text_value[:section_cap]}")
    return "\n".join(lines)


def _deterministic_fallback(state: MedGraphState, context_block: str) -> str:
    """无可用 LLM 时回显说明书原文与检索提示，不生成用药建议。"""
    lines = [
        "【用药咨询 · 说明书资料】",
        f"识别意图：{state.get('intent', 'general')}，焦点：{state.get('focus', 'general')}。",
        "当前无可用大模型，以下为系统检索到的说明书原始资料，不能作为用药指导；"
        "具体用法用量请遵医嘱或咨询药师。",
        "",
        context_block[:4000],
    ]
    return "\n".join(lines)

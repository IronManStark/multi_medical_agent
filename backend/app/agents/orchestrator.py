import logging
from collections.abc import AsyncIterator

from app.agents.memory import load_conversation_history, save_working_state
from app.agents.registry import AGENT_REGISTRY
from app.llm.factory import FINAL_ANSWER_TAG, is_llm_ready

logger = logging.getLogger(__name__)

_ROUTE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("record_qc", ("病历", "质检", "质控", "住院", "病程", "查房", "评分", "甲级", "乙级", "丙级")),
    ("physical_report", ("体检", "化验单", "检验报告", "指标", "参考范围")),
    ("smart_consultation", ("症状", "疼", "痛", "发烧", "发热", "咳嗽", "腹泻", "挂什么科", "分诊")),
    ("medication_advisor", ("药", "说明书", "剂量", "用法", "禁忌", "副作用", "不良反应")),
)


def _result_dict(result: dict, agent_id: str) -> dict:
    return {
        "answer": result.get("answer", ""),
        "agent_id": agent_id,
        "intent": result.get("intent"),
        "model_used": result.get("model_used"),
        "retrieved_rules": result.get("retrieved_rules", []),
        "clinical_scope": result.get("clinical_scope"),
        "medicine_refs": result.get("medicine_refs", []),
        "report_summary": result.get("report_summary"),
        "consult_stage": result.get("consult_stage"),
        "urgency": result.get("urgency"),
        "red_flags": result.get("red_flags", []),
        "departments": result.get("departments", []),
        "differential": result.get("differential", []),
        "profile_summary": result.get("profile_summary", []),
        "follow_up_question": result.get("follow_up_question"),
        "report_id": result.get("report_id"),
        "report_uuid": result.get("report_uuid"),
        "report_name": result.get("report_name"),
        "score": result.get("score"),
        "grade": result.get("grade"),
        "react_trace": result.get("react_trace", []),
    }


class PlatformOrchestrator:
    async def route_agent_id(self, user_input: str, agent_id: str | None) -> str:
        if agent_id and AGENT_REGISTRY.get(agent_id):
            return agent_id

        text = user_input or ""
        for candidate_id, keywords in _ROUTE_KEYWORDS:
            if AGENT_REGISTRY.get(candidate_id) and any(k in text for k in keywords):
                return candidate_id
        return AGENT_REGISTRY.default_agent().agent_id

    async def _prepare(self, payload: dict) -> tuple[str, dict | None, dict]:
        agent_id = await self.route_agent_id(payload.get("user_input", ""), payload.get("agent_id"))
        agent = AGENT_REGISTRY.get(agent_id)

        session_uuid = payload.get("session_uuid")
        history = await load_conversation_history(session_uuid) if session_uuid else []
        current_input = payload.get("user_input", "")
        if (
            history
            and history[-1].get("role") == "user"
            and history[-1].get("content") == current_input[:2000]
        ):
            history = history[:-1]

        run_payload = {**payload, "agent_id": agent_id, "history_messages": history}
        return agent_id, agent, run_payload

    async def _remember(self, payload: dict, result: dict) -> None:
        session_uuid = payload.get("session_uuid")
        if not session_uuid:
            return
        await save_working_state(
            session_uuid,
            {
                "visit_no": result.get("resolved_visit_no") or payload.get("visit_no"),
                "clinical_scope": result.get("clinical_scope"),
                "last_intent": result.get("intent"),
                "last_report_id": payload.get("report_id"),
            },
        )

    async def run(self, payload: dict) -> dict:
        agent_id, agent, run_payload = await self._prepare(payload)
        if agent is None:
            return {
                "answer": f"Agent [{agent_id}] 尚未上线。",
                "agent_id": agent_id,
                "model_used": None,
                "retrieved_rules": [],
            }

        logger.info(
            "编排路由 -> %s | llm_ready=%s | history=%d 条",
            agent_id,
            is_llm_ready(payload.get("model_name")),
            len(run_payload.get("history_messages", [])),
        )
        result = await agent.build_graph().ainvoke(run_payload)
        await self._remember(payload, result)
        return _result_dict(result, agent_id)

    async def run_stream(self, payload: dict) -> AsyncIterator[dict]:
        agent_id, agent, run_payload = await self._prepare(payload)
        if agent is None:
            answer = f"Agent [{agent_id}] 尚未上线。"
            yield {"type": "token", "data": answer}
            yield {"type": "done", "data": {
                "answer": answer, "agent_id": agent_id,
                "model_used": None, "retrieved_rules": [],
            }}
            return

        logger.info(
            "编排流式路由 -> %s | llm_ready=%s | history=%d 条",
            agent_id,
            is_llm_ready(payload.get("model_name")),
            len(run_payload.get("history_messages", [])),
        )

        streamed = False
        final_state: dict = {}
        graph = agent.build_graph()

        async for event in graph.astream_events(run_payload, version="v2"):
            kind = event.get("event")
            if kind == "on_chat_model_stream":
                if FINAL_ANSWER_TAG in event.get("tags", []):
                    chunk = event.get("data", {}).get("chunk")
                    content = getattr(chunk, "content", "") or ""
                    if content:
                        streamed = True
                        yield {"type": "token", "data": content}
            elif kind == "on_chain_end" and event.get("name") == "LangGraph":
                final_state = event.get("data", {}).get("output", {}) or {}

        if not streamed:
            answer = final_state.get("answer", "")
            if answer:
                yield {"type": "token", "data": answer}

        await self._remember(payload, final_state)
        yield {"type": "done", "data": _result_dict(final_state, agent_id)}


orchestrator = PlatformOrchestrator()

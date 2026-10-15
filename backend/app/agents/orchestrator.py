"""平台级编排器（LangGraph 平台编排）。

职责：
1. 接收用户输入与目标 Agent（缺省时按描述做意图路由，当前默认病历质检）；
2. 注入短期对话记忆（近 N 轮历史）；
3. 调用对应 Agent 的编译子图执行；
4. 回传报告/ReAct 轨迹等结构化产物，并把工作上下文写入 Redis；
5. 未来扩展：按任务类型自动选择不同模型、跨 Agent 协作、human-in-the-loop。
"""
import logging

from app.agents.memory import load_conversation_history, save_working_state
from app.agents.registry import AGENT_REGISTRY
from app.llm.factory import is_llm_ready

logger = logging.getLogger(__name__)


class PlatformOrchestrator:
    async def route_agent_id(self, user_input: str, agent_id: str | None) -> str:
        """缺省 agent_id 时的自动路由。"""
        if agent_id and AGENT_REGISTRY.get(agent_id):
            return agent_id
        # TODO: 多 Agent 上线后接入 LLM，基于各 Agent 的 name/description 做意图分类
        return AGENT_REGISTRY.default_agent().agent_id

    async def run(self, payload: dict) -> dict:
        agent_id = await self.route_agent_id(payload.get("user_input", ""), payload.get("agent_id"))
        agent = AGENT_REGISTRY.get(agent_id)
        if agent is None:
            return {
                "answer": f"Agent [{agent_id}] 尚未上线。",
                "agent_id": agent_id,
                "model_used": None,
                "retrieved_rules": [],
            }

        # 短期记忆：注入历史对话（当前轮用户消息已先入库，需去重）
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
        logger.info(
            "编排路由 -> %s | llm_ready=%s | history=%d 条",
            agent_id,
            is_llm_ready(payload.get("model_name")),
            len(history),
        )
        graph = agent.build_graph()
        result = await graph.ainvoke(run_payload)

        # 工作态记忆：记住本次解析到的住院/报告上下文
        if session_uuid:
            await save_working_state(
                session_uuid,
                {
                    "visit_no": result.get("resolved_visit_no") or payload.get("visit_no"),
                    "clinical_scope": result.get("clinical_scope"),
                    "last_intent": result.get("intent"),
                    "last_report_id": payload.get("report_id"),
                },
            )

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


orchestrator = PlatformOrchestrator()

"""智能问诊 Agent：组装 LangGraph 子图并暴露为平台 Agent。

图结构：
  START
    → emergency_gate   确定性红旗安全闸（A 级直接短路，不调用 LLM）
    → intake_struct    LLM 急症辅判 + 主诉/病史结构化（跨轮档案合并）
    → gap_interview    模板缺口追问（≤3 轮，可被"直接给建议"跳过）
    → retrieve         疾病/指南 RAG 召回 + 症状→科室确定性路由
    → assess           结构化鉴别评估 + 统一排版分诊报告
  END
（急症命中 → emergency_advice → END；追问 → followup_reply → END）
"""
from langgraph.graph import END, START, StateGraph

from app.agents.base import AgentDescriptor, BaseAgent
from app.agents.consultation import nodes
from app.agents.consultation.state import ConsultGraphState


def _after_gate(state: ConsultGraphState) -> str:
    return "emergency_advice" if state.get("red_flags") else "intake_struct"


def _after_intake(state: ConsultGraphState) -> str:
    if state.get("red_flags") or state.get("llm_emergency"):
        return "emergency_advice"
    return "gap_interview"


def _after_gap(state: ConsultGraphState) -> str:
    return "followup_reply" if state.get("consult_stage") == "followup" else "retrieve"


def build_consultation_graph():
    graph = StateGraph(ConsultGraphState)
    graph.add_node("emergency_gate", nodes.emergency_gate_node)
    graph.add_node("intake_struct", nodes.intake_struct_node)
    graph.add_node("gap_interview", nodes.gap_interview_node)
    graph.add_node("followup_reply", nodes.followup_reply_node)
    graph.add_node("retrieve", nodes.retrieve_knowledge_node)
    graph.add_node("assess", nodes.assess_node)
    graph.add_node("emergency_advice", nodes.emergency_advice_node)

    graph.add_edge(START, "emergency_gate")
    graph.add_conditional_edges(
        "emergency_gate", _after_gate,
        {"emergency_advice": "emergency_advice", "intake_struct": "intake_struct"},
    )
    graph.add_conditional_edges(
        "intake_struct", _after_intake,
        {"emergency_advice": "emergency_advice", "gap_interview": "gap_interview"},
    )
    graph.add_conditional_edges(
        "gap_interview", _after_gap,
        {"followup_reply": "followup_reply", "retrieve": "retrieve"},
    )
    graph.add_edge("followup_reply", END)
    graph.add_edge("retrieve", "assess")
    graph.add_edge("assess", END)
    graph.add_edge("emergency_advice", END)
    return graph.compile()


class SmartConsultationAgent(BaseAgent):
    descriptor = AgentDescriptor(
        agent_id="smart_consultation",
        name="智能问诊",
        description=(
            "门诊诊前智能问诊：急症红旗识别、多轮病史采集、可能疾病方向鉴别、"
            "就诊科室分诊与检查方向建议（不开处方、不替代诊断）"
        ),
        enabled=True,
        icon="ChatDotRound",
    )

    def build_graph(self):
        return build_consultation_graph()


def build_smart_consultation_agent() -> BaseAgent:
    return SmartConsultationAgent()

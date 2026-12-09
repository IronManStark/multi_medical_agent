from langgraph.graph import END, START, StateGraph

from app.agents.base import AgentDescriptor, BaseAgent
from app.agents.medication import nodes
from app.agents.medication.state import MedGraphState


def build_medication_graph():
    graph = StateGraph(MedGraphState)
    graph.add_node("parse_consult_intent", nodes.parse_consult_intent_node)
    graph.add_node("retrieve_medicine", nodes.retrieve_medicine_node)
    graph.add_node("compose_reply", nodes.compose_reply_node)

    graph.add_edge(START, "parse_consult_intent")
    graph.add_edge("parse_consult_intent", "retrieve_medicine")
    graph.add_edge("retrieve_medicine", "compose_reply")
    graph.add_edge("compose_reply", END)
    return graph.compile()


class MedicationAdvisorAgent(BaseAgent):
    descriptor = AgentDescriptor(
        agent_id="medication_advisor",
        name="用药咨询",
        description=(
            "基于药品说明书知识库解答用法用量、不良反应、禁忌、注意事项、药物相互作用，"
            "并支持按疾病/症状咨询可用药品"
        ),
        enabled=True,
        icon="Box",
    )

    def build_graph(self):
        return build_medication_graph()


def build_medication_advisor_agent() -> BaseAgent:
    return MedicationAdvisorAgent()

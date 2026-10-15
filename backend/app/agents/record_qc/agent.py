"""病历文书质检 Agent：组装 LangGraph 子图并暴露为平台 Agent。

图结构：
  START
    → understand_intent     意图识别（rule_query / quality_check / general）
    → react_tools           ReAct：自主 function calling 解析住院/调 HIS 数据
    → retrieve_regulations  RAG：Milvus 向量召回质控规范条文
    → aggregate_context     聚合"患者+一次住院"bundle（文书元数据/正文/确定性预检）
    → make_plan             Planning：按病例特征生成维度检查计划（仅质检意图）
    → generate_answer       结论生成（注入历史记忆+计划+条文+预检+文书正文）
    → persist_report        结构化报告与评分落库（仅质检意图）
  END
"""
from langgraph.graph import END, START, StateGraph

from app.agents.base import AgentDescriptor, BaseAgent
from app.agents.record_qc import nodes, planner
from app.agents.record_qc.react_tools import react_tools_node
from app.agents.record_qc.state import QcGraphState


def build_record_qc_graph():
    graph = StateGraph(QcGraphState)
    graph.add_node("understand_intent", nodes.understand_intent_node)
    graph.add_node("react_tools", react_tools_node)
    graph.add_node("retrieve_regulations", nodes.retrieve_regulations_node)
    graph.add_node("aggregate_context", nodes.aggregate_clinical_context_node)
    graph.add_node("make_plan", planner.plan_node)
    graph.add_node("generate_answer", nodes.generate_answer_node)
    graph.add_node("persist_report", nodes.persist_report_node)

    graph.add_edge(START, "understand_intent")
    graph.add_edge("understand_intent", "react_tools")
    graph.add_edge("react_tools", "retrieve_regulations")
    graph.add_edge("retrieve_regulations", "aggregate_context")
    graph.add_edge("aggregate_context", "make_plan")
    graph.add_edge("make_plan", "generate_answer")
    graph.add_edge("generate_answer", "persist_report")
    graph.add_edge("persist_report", END)
    return graph.compile()


class RecordQcAgent(BaseAgent):
    descriptor = AgentDescriptor(
        agent_id="record_qc",
        name="病历文书质检",
        description=(
            "依据《病历书写基本规范》、浙江省住院病历质量检查评分表、国家电子病历规范及院内规则，"
            "以患者一次住院为单位对全部病历文书进行质量检查与评分"
        ),
        enabled=True,
        icon="DocumentChecked",
    )

    def build_graph(self):
        return build_record_qc_graph()


def build_record_qc_agent() -> BaseAgent:
    return RecordQcAgent()

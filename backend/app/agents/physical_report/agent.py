"""体检报告解读 Agent：组装 LangGraph 子图并暴露为平台 Agent。

图结构：
  START → load_report → extract_indicators → respond → persist → END
（未绑定报告时 load_report 直接返回上传引导并短路）
"""
from langgraph.graph import END, START, StateGraph

from app.agents.base import AgentDescriptor, BaseAgent
from app.agents.physical_report import nodes
from app.agents.physical_report.state import ReportGraphState


def _after_load(state: ReportGraphState) -> str:
    return "respond" if not state.get("report") else "extract_indicators"


def build_physical_report_graph():
    graph = StateGraph(ReportGraphState)
    graph.add_node("load_report", nodes.load_report_node)
    graph.add_node("extract_indicators", nodes.extract_indicators_node)
    graph.add_node("respond", nodes.respond_node)
    graph.add_node("persist", nodes.persist_node)

    graph.add_edge(START, "load_report")
    graph.add_conditional_edges(
        "load_report", _after_load,
        {"respond": "respond", "extract_indicators": "extract_indicators"},
    )
    graph.add_edge("extract_indicators", "respond")
    graph.add_edge("respond", "persist")
    graph.add_edge("persist", END)
    return graph.compile()


class PhysicalReportAgent(BaseAgent):
    descriptor = AgentDescriptor(
        agent_id="physical_report",
        name="体检报告解读",
        description=(
            "上传 PDF / Word / Excel / 图片体检报告，自动抽取检验指标并按参考范围标注异常，"
            "给出通俗解读、复查与就医建议（不替代诊断）"
        ),
        enabled=True,
        icon="TrendCharts",
    )

    def build_graph(self):
        return build_physical_report_graph()


def build_physical_report_agent() -> BaseAgent:
    return PhysicalReportAgent()

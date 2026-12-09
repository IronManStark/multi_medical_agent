"""平台全部 Agent 在此导入注册。"""
from app.agents.consultation.agent import build_smart_consultation_agent
from app.agents.medication.agent import build_medication_advisor_agent
from app.agents.physical_report.agent import build_physical_report_agent
from app.agents.record_qc.agent import build_record_qc_agent
from app.agents.registry import AGENT_REGISTRY, get_agent, list_agents

# ---- 注册顺序即前端侧边栏展示顺序：智能问诊 / 用药咨询 / 体检报告解读 / 病历文书质检 ----
AGENT_REGISTRY.register(build_smart_consultation_agent())
AGENT_REGISTRY.register(build_medication_advisor_agent())
AGENT_REGISTRY.register(build_physical_report_agent())
AGENT_REGISTRY.register(build_record_qc_agent())

__all__ = ["AGENT_REGISTRY", "get_agent", "list_agents"]

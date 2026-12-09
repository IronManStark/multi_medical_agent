from dataclasses import dataclass


@dataclass(frozen=True)
class MenuItem:
    code: str
    name: str
    kind: str


MENU_CATALOG: list[MenuItem] = [
    MenuItem("chat", "对话工作台", "function"),
    MenuItem("knowledge", "质控规范知识库", "function"),
    MenuItem("reports", "质检报告台账", "function"),
    MenuItem("health", "基础设施状态", "function"),
    MenuItem("agent_smart_consultation", "智能问诊", "agent"),
    MenuItem("agent_medication_advisor", "用药咨询", "agent"),
    MenuItem("agent_physical_report", "体检报告解读", "agent"),
    MenuItem("agent_record_qc", "病历文书质检", "agent"),
]


def menu_codes() -> list[str]:
    return [m.code for m in MENU_CATALOG]


def agent_permission_code(agent_id: str) -> str:
    return f"agent_{agent_id}"

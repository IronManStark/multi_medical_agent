"""体检报告解读子图共享状态。"""
from typing import Any, TypedDict


class ReportGraphState(TypedDict, total=False):
    # 输入
    user_input: str
    session_uuid: str
    agent_id: str
    model_name: str | None
    report_id: str | None          # 前端绑定的体检报告 UUID
    history_messages: list[dict[str, str]]

    # 报告数据（唯一事实源来自 PhysicalReport.parsed_text）
    report: dict[str, Any]
    mode: str                      # interpret（整篇解读） / qa（针对报告提问）
    patient_sex: str | None

    # 结构化产物
    indicators: list[dict[str, Any]]
    abnormal: list[dict[str, Any]]
    report_meta: dict[str, Any]

    # 输出（编排器/SSE 透传）
    report_uuid: str | None
    report_name: str | None
    report_summary: dict[str, Any] | None
    answer: str
    model_used: str | None

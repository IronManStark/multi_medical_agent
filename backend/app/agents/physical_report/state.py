from typing import Any, TypedDict


class ReportGraphState(TypedDict, total=False):
    user_input: str
    session_uuid: str
    agent_id: str
    model_name: str | None
    report_id: str | None
    history_messages: list[dict[str, str]]

    report: dict[str, Any]
    mode: str
    patient_sex: str | None

    indicators: list[dict[str, Any]]
    abnormal: list[dict[str, Any]]
    report_meta: dict[str, Any]

    report_uuid: str | None
    report_name: str | None
    report_summary: dict[str, Any] | None
    answer: str
    model_used: str | None

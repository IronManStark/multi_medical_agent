from typing import Any, TypedDict


class QcGraphState(TypedDict, total=False):
    user_input: str
    session_uuid: str
    agent_id: str
    model_name: str | None
    visit_no: str | None
    patient_id: int | None
    admission_id: int | None

    history_messages: list[dict[str, str]]

    react_trace: list[dict[str, Any]]
    react_summary: str | None
    resolved_visit_no: str | None

    intent: str
    plan: dict[str, Any] | None
    retrieved_rules: list[dict[str, Any]]
    clinical_scope: dict[str, Any] | None
    qc_bundle: dict[str, Any] | None

    answer: str
    model_used: str | None
    semantic_findings: list[dict[str, Any]]
    summary: str | None
    report_id: int | None
    report_uuid: str | None
    score: float | None
    grade: str | None
    veto: bool | None
    veto_count: int
    dedup_removed: int
    scored_result: Any | None

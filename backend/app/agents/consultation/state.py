from typing import Any, TypedDict


class ConsultGraphState(TypedDict, total=False):
    user_input: str
    session_uuid: str
    agent_id: str
    model_name: str | None
    history_messages: list[dict[str, str]]

    profile: dict[str, Any]

    consult_stage: str

    red_flags: list[dict[str, Any]]
    b_warnings: list[dict[str, Any]]
    llm_emergency: dict[str, Any] | None

    follow_up_question: str | None
    skip_interview: bool

    disease_hits: list[dict[str, Any]]
    guideline_hits: list[dict[str, Any]]
    routed_departments: list[dict[str, Any]]

    assessment: dict[str, Any]

    urgency: str | None
    departments: list[dict[str, Any]]
    differential: list[dict[str, Any]]
    profile_summary: list[dict[str, Any]]
    answer: str
    model_used: str | None

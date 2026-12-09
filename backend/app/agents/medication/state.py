from typing import Any, TypedDict


class MedGraphState(TypedDict, total=False):
    user_input: str
    session_uuid: str
    agent_id: str
    model_name: str | None

    history_messages: list[dict[str, str]]

    intent: str
    medicines: list[str]
    disease: str | None
    focus: str
    parse_confident: bool

    resolved_medicines: list[dict[str, Any]]
    disease_candidates: list[dict[str, Any]]
    retrieval_notes: list[str]

    answer: str
    model_used: str | None
    medicine_refs: list[dict[str, Any]]

"""智能问诊子图共享状态。"""
from typing import Any, TypedDict


class ConsultGraphState(TypedDict, total=False):
    # 输入
    user_input: str
    session_uuid: str
    agent_id: str
    model_name: str | None
    history_messages: list[dict[str, str]]

    # 结构化问诊档案（跨轮持久化在 Redis，每轮读入并增量合并）
    profile: dict[str, Any]

    # 阶段：emergency（急症短路）/ followup（继续追问）/ assessment（出评估）
    consult_stage: str

    # 安全闸门
    red_flags: list[dict[str, Any]]      # A 级：立即急诊（短路依据）
    b_warnings: list[dict[str, Any]]     # B 级：高危警示（评估页强提醒）
    llm_emergency: dict[str, Any] | None # LLM 辅判急症

    # 追问
    follow_up_question: str | None
    skip_interview: bool                 # 用户明确要求直接出建议

    # 知识检索
    disease_hits: list[dict[str, Any]]   # 向量召回的疾病候选（含回表正文）
    guideline_hits: list[dict[str, Any]] # 指南/科普块
    routed_departments: list[dict[str, Any]]  # 确定性症状→科室路由结果

    # 评估产物
    assessment: dict[str, Any]

    # 输出（供编排器/SSE 透传给前端的结构化字段）
    urgency: str | None
    departments: list[dict[str, Any]]
    differential: list[dict[str, Any]]
    profile_summary: list[dict[str, Any]]
    answer: str
    model_used: str | None

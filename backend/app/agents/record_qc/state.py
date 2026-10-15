"""病历质检子图的共享状态。"""
from typing import Any, TypedDict


class QcGraphState(TypedDict, total=False):
    # 输入
    user_input: str
    session_uuid: str
    agent_id: str
    model_name: str | None
    visit_no: str | None          # 显式绑定的 HIS 住院号
    patient_id: int | None
    admission_id: int | None

    # 上下文记忆
    history_messages: list[dict[str, str]]   # 近 N 轮对话（短期记忆）

    # ReAct
    react_trace: list[dict[str, Any]]        # 工具调用轨迹
    react_summary: str | None
    resolved_visit_no: str | None            # ReAct 从对话中解析出的住院号

    # 主链路产物
    intent: str
    plan: dict[str, Any] | None              # Planning 质检计划
    retrieved_rules: list[dict[str, Any]]
    clinical_scope: dict[str, Any] | None
    qc_bundle: dict[str, Any] | None

    # 输出
    answer: str
    model_used: str | None
    semantic_findings: list[dict[str, Any]]  # LLM 结构化抽取的语义问题
    summary: str | None                      # 总体结论摘要
    report_id: int | None                    # 落库的结构化质检报告ID
    report_uuid: str | None
    score: float | None
    grade: str | None
    veto: bool | None
    veto_count: int
    dedup_removed: int
    scored_result: Any | None                # 评分引擎完整结果（落库复用）

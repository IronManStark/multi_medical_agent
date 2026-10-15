"""用药咨询子图的共享状态。"""
from typing import Any, TypedDict


class MedGraphState(TypedDict, total=False):
    # 输入
    user_input: str
    session_uuid: str
    agent_id: str
    model_name: str | None

    # 短期记忆（近 N 轮历史，用于多轮省略与指代消解）
    history_messages: list[dict[str, str]]

    # 意图解析产物
    intent: str            # medicine_usage / medicine_detail / disease_medicine / general
    medicines: list[str]   # 用户提到的药品名（通用名或商品名，可多个）
    disease: str | None    # 疾病/症状表述
    focus: str             # dosage/adverse/contraindication/caution/interaction/...
    parse_confident: bool  # LLM 结构化解析是否成功（失败走关键词兜底）

    # 检索产物
    resolved_medicines: list[dict[str, Any]]   # 指定药品：名称解析 + 说明书回表
    disease_candidates: list[dict[str, Any]]   # 疾病问药：向量召回候选药品
    retrieval_notes: list[str]                 # 检索过程说明（未命中/歧义提示）

    # 输出
    answer: str
    model_used: str | None
    medicine_refs: list[dict[str, Any]]        # 本次回答引用的药品（供前端展示来源）

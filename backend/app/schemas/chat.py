"""对话相关请求 / 响应模型。"""
from pydantic import BaseModel, Field


class SessionCreateRequest(BaseModel):
    agent_id: str = Field(default="record_qc", description="Agent 标识")
    title: str | None = Field(default=None, description="会话标题")
    model_name: str | None = Field(default=None, description="使用的模型配置名")
    visit_no: str | None = Field(default=None, description="绑定的 HIS 住院号")
    patient_id: int | None = None
    admission_id: int | None = None


class SessionInfo(BaseModel):
    session_uuid: str
    agent_id: str
    title: str | None
    model_name: str | None
    visit_no: str | None = None


class ChatStreamRequest(BaseModel):
    session_uuid: str
    message: str = Field(min_length=1)
    model_name: str | None = None
    visit_no: str | None = None
    patient_id: int | None = None
    admission_id: int | None = None
    report_id: str | None = Field(default=None, description="绑定的体检报告 UUID")

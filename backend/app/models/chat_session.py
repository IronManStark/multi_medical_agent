"""智能体会话与消息（元数据落 MySQL，运行态上下文缓存 Redis）。"""
from sqlalchemy import BigInteger, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, PkMixin, TimestampMixin


class ChatSession(Base, PkMixin, TimestampMixin):
    __tablename__ = "chat_session"
    __table_args__ = (Index("idx_session_uuid", "session_uuid", unique=True),)

    session_uuid: Mapped[str] = mapped_column(String(64), comment="对外会话UUID")
    agent_id: Mapped[str] = mapped_column(String(64), comment="Agent 标识")
    title: Mapped[str | None] = mapped_column(String(255), default="新会话", comment="会话标题")
    model_name: Mapped[str | None] = mapped_column(String(64), comment="使用的模型名")
    visit_no: Mapped[str | None] = mapped_column(String(32), comment="绑定的HIS住院号(可空)")
    patient_id: Mapped[int | None] = mapped_column(BigInteger, comment="关联患者ID(可空)")
    admission_id: Mapped[int | None] = mapped_column(BigInteger, comment="关联住院就诊ID(可空)")


class ChatMessage(Base, PkMixin, TimestampMixin):
    __tablename__ = "chat_message"
    __table_args__ = (Index("idx_session_msg", "session_id", "id"),)

    session_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("chat_session.id"), comment="会话ID"
    )
    role: Mapped[str] = mapped_column(String(16), comment="角色: user/assistant/system")
    content: Mapped[str] = mapped_column(Text, comment="消息内容")
    model_name: Mapped[str | None] = mapped_column(String(64), comment="生成所用模型")

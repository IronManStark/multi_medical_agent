"""医疗文书元数据（键值）存 MySQL，文书正文内容存 Elasticsearch。"""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, PkMixin, TimestampMixin


class MedicalDocument(Base, PkMixin, TimestampMixin):
    __tablename__ = "medical_document"
    __table_args__ = (
        Index("idx_admission_doc", "admission_id", "doc_type"),
        Index("idx_es_doc", "es_index", "es_doc_id"),
    )

    patient_id: Mapped[int] = mapped_column(BigInteger, comment="患者ID(冗余便于检索)")
    admission_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("admission.id"), comment="所属住院就诊ID"
    )
    doc_type: Mapped[str] = mapped_column(
        String(64),
        comment="文书类型: admission_record/discharge_summary/progress_note/order_sheet/...",
    )
    doc_title: Mapped[str | None] = mapped_column(String(255), comment="文书标题")
    es_index: Mapped[str] = mapped_column(String(64), default="medical_document_content")
    es_doc_id: Mapped[str | None] = mapped_column(String(64), comment="ES 正文文档ID")
    source_system: Mapped[str | None] = mapped_column(String(32), comment="来源系统: HIS/EMR/...")
    version: Mapped[int] = mapped_column(default=1, comment="文书版本号")
    status: Mapped[str] = mapped_column(String(16), default="draft", comment="状态")
    author: Mapped[str | None] = mapped_column(String(64), comment="书写人")
    authored_at: Mapped[datetime | None] = mapped_column(DateTime, comment="书写时间")
    remark: Mapped[str | None] = mapped_column(Text, comment="备注")

"""结构化质检报告与缺陷明细（可归档、可统计、可整改跟踪）。"""
from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, PkMixin, TimestampMixin


class QcReport(Base, PkMixin, TimestampMixin):
    __tablename__ = "qc_report"
    __table_args__ = (
        Index("idx_qcr_visit", "visit_no", "created_at"),
        Index("idx_qcr_session", "session_uuid"),
    )

    report_uuid: Mapped[str] = mapped_column(String(40), unique=True, comment="对外报告UUID")
    session_uuid: Mapped[str | None] = mapped_column(String(40), comment="来源会话")
    visit_no: Mapped[str] = mapped_column(String(32), comment="HIS住院号")
    chart_no: Mapped[str | None] = mapped_column(String(32))
    patient_name: Mapped[str | None] = mapped_column(String(128))
    department: Mapped[str | None] = mapped_column(String(64))
    admit_time: Mapped[str | None] = mapped_column(String(32))
    discharge_time: Mapped[str | None] = mapped_column(String(32))
    document_total: Mapped[int | None] = mapped_column(Integer, comment="文书总数")

    score: Mapped[float] = mapped_column(Numeric(5, 1), default=100, comment="参考评分")
    grade: Mapped[str] = mapped_column(String(8), comment="甲级/乙级/丙级")
    veto: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否触发单项否决")
    summary: Mapped[str | None] = mapped_column(Text, comment="总体结论摘要")
    report_md: Mapped[str] = mapped_column(Text, comment="完整 Markdown 报告")
    plan_json: Mapped[str | None] = mapped_column(Text, comment="质检计划JSON")
    model_used: Mapped[str | None] = mapped_column(String(64))


class QcReportFinding(Base, PkMixin, TimestampMixin):
    __tablename__ = "qc_report_finding"
    __table_args__ = (Index("idx_qcrf_report", "report_id"),)

    report_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("qc_report.id"), comment="所属报告"
    )
    source: Mapped[str] = mapped_column(
        String(16), comment="来源: deterministic(系统预检)/llm(语义检查)"
    )
    severity: Mapped[str] = mapped_column(String(4), comment="A/B/C")
    rule_code: Mapped[str | None] = mapped_column(String(64), comment="违反条文编码")
    dimension: Mapped[str | None] = mapped_column(String(32), comment="检查维度")
    doc_name: Mapped[str | None] = mapped_column(String(255), comment="涉及文书")
    title: Mapped[str | None] = mapped_column(String(255), comment="问题标题")
    detail: Mapped[str | None] = mapped_column(Text, comment="问题描述与事实")
    suggestion: Mapped[str | None] = mapped_column(Text, comment="修改建议")
    deduction: Mapped[float] = mapped_column(
        Numeric(5, 1), default=0, comment="参考扣分值"
    )
    veto: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否单项否决项")

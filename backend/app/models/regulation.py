"""质控规范条文（版本化知识库的关系型元数据）。

向量正文在 Milvus；MySQL 保存条文的来源、版本、章节、分值、生效状态等，
便于后台维护、审计与按版本回溯。唯一键 (rule_code, version)。
"""
from sqlalchemy import Boolean, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, PkMixin, TimestampMixin


class QcRegulationRule(Base, PkMixin, TimestampMixin):
    __tablename__ = "qc_regulation_rule"
    __table_args__ = (
        UniqueConstraint("rule_code", "version", name="uk_rule_code_version"),
        Index("idx_rule_source_active", "source", "active"),
    )

    rule_code: Mapped[str] = mapped_column(String(64), comment="条文编码，如 WB-007")
    source: Mapped[str] = mapped_column(
        String(32),
        comment="来源: writing_basic/zhejiang_score/national_emr/hospital_internal",
    )
    version: Mapped[str] = mapped_column(String(32), default="v1", comment="规范版本号")
    chapter: Mapped[str | None] = mapped_column(String(128), comment="所属章节")
    title: Mapped[str] = mapped_column(String(255), comment="条文标题/摘要")
    content: Mapped[str] = mapped_column(Text, comment="条文正文")
    severity: Mapped[str | None] = mapped_column(
        String(16), default="B", comment="缺陷等级: A(重度/单项否决)/B(中度)/C(轻度)"
    )
    score_weight: Mapped[float | None] = mapped_column(
        Numeric(5, 1), nullable=True, comment="评分表扣分权重（可空）"
    )
    is_veto: Mapped[bool] = mapped_column(
        Boolean, default=False, comment="是否单项否决项（浙江2021评分表）"
    )
    check_dimension: Mapped[str | None] = mapped_column(
        String(32), comment="质检维度: timeliness/completeness/consent/format"
    )
    need_confirm: Mapped[bool] = mapped_column(
        Boolean, default=False,
        comment="模板条文是否需医院核对官方原文后使用",
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否生效")
    embedded: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否已向量化入库")

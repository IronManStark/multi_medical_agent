"""智能问诊诊疗知识库 ORM 模型（平台运营库 medical_agent）。

五张表分工：
- ClinDepartment        挂号科室字典（分诊目标）
- ClinRedFlag           红旗急症确定性规则（安全闸门，LLM 不得改写其 advice）
- ClinSymptomRoute      症状关键词 → 科室 确定性路由
- ClinInterviewTemplate 分主诉问诊模板（病史采集追问字段）
- ClinDisease           疾病知识（鉴别评估依据，同时作为疾病向量库的数据源）
"""
from sqlalchemy import Boolean, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, PkMixin, TimestampMixin


class ClinDepartment(Base, PkMixin, TimestampMixin):
    __tablename__ = "clin_department"
    __table_args__ = (
        UniqueConstraint("dept_code", name="uk_clin_dept_code"),
        Index("idx_clin_dept_active", "active"),
    )

    dept_code: Mapped[str] = mapped_column(String(32), comment="科室编码，如 internal/gastro")
    name: Mapped[str] = mapped_column(String(64), comment="科室名称")
    parent_code: Mapped[str | None] = mapped_column(String(32), comment="上级科室编码")
    aliases: Mapped[str | None] = mapped_column(
        String(512), comment="别名/俗称，顿号分隔，如 消化内科、肠胃科"
    )
    emergency: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否急诊科室")
    sort_no: Mapped[int] = mapped_column(Integer, default=100, comment="展示排序")
    active: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")


class ClinRedFlag(Base, PkMixin, TimestampMixin):
    __tablename__ = "clin_red_flag"
    __table_args__ = (
        UniqueConstraint("rule_code", name="uk_clin_redflag_code"),
        Index("idx_clin_redflag_active", "active", "level"),
    )

    rule_code: Mapped[str] = mapped_column(String(32), comment="红旗规则编码，如 RF-CHEST-01")
    title: Mapped[str] = mapped_column(String(128), comment="规则名称，如 急性胸痛")
    level: Mapped[str] = mapped_column(
        String(4), default="A",
        comment="A=立即急诊(短路拦截)；B=高危警示(强提醒并建议尽快就医)",
    )
    # 组内 AND（空格分隔）、组间 OR（| 分隔），如 "胸痛 AND 大汗|持续 AND 胸痛 AND 压榨样"
    keyword_groups: Mapped[str] = mapped_column(
        String(1024), comment="关键词组：组内AND(空格) 组间OR(|)"
    )
    advice: Mapped[str] = mapped_column(Text, comment="确定性处置建议原文（安全结论，禁止改写）")
    dept_hint: Mapped[str | None] = mapped_column(String(256), comment="建议就诊去向，如 急诊内科/胸痛中心")
    sort_no: Mapped[int] = mapped_column(Integer, default=100)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ClinSymptomRoute(Base, PkMixin, TimestampMixin):
    __tablename__ = "clin_symptom_route"
    __table_args__ = (
        UniqueConstraint("symptom_keyword", "dept_code", name="uk_clin_route"),
        Index("idx_clin_route_active", "active", "priority"),
    )

    symptom_keyword: Mapped[str] = mapped_column(String(64), comment="症状/主诉关键词，如 腹泻")
    aliases: Mapped[str | None] = mapped_column(
        String(512), comment="同义说法，顿号分隔，如 拉肚子、拉稀、肚子疼伴腹泻"
    )
    dept_code: Mapped[str] = mapped_column(String(32), comment="路由科室编码")
    priority: Mapped[int] = mapped_column(
        Integer, default=50, comment="优先级，越大越优先（多规则命中时取高者）"
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ClinInterviewTemplate(Base, PkMixin, TimestampMixin):
    __tablename__ = "clin_interview_template"
    __table_args__ = (
        UniqueConstraint("scope_keyword", "field_code", name="uk_clin_template"),
        Index("idx_clin_template_scope", "scope_keyword", "sort_no"),
    )

    scope_keyword: Mapped[str] = mapped_column(
        String(64), comment="适用主诉/症状关键词，如 发热；ALL 表示通用基线问题"
    )
    field_code: Mapped[str] = mapped_column(
        String(32), comment="病史字段编码: onset/duration/severity/location/character/"
                            "accompany/negatives/triggers/relieving/temperature/"
                            "frequency/past_history/meds/allergy/special_pop"
    )
    field_label: Mapped[str] = mapped_column(String(64), comment="字段中文名，如 体温")
    ask_prompt: Mapped[str] = mapped_column(String(255), comment="追问话术，如 体温最高多少度？")
    required: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否关键缺口")
    sort_no: Mapped[int] = mapped_column(Integer, default=100)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ClinDisease(Base, PkMixin, TimestampMixin):
    __tablename__ = "clin_disease"
    __table_args__ = (
        UniqueConstraint("disease_code", name="uk_clin_disease_code"),
        Index("idx_clin_disease_active", "active"),
    )

    disease_code: Mapped[str] = mapped_column(String(32), comment="疾病编码，如 DISEASE-GASTRO-ACUTE")
    name: Mapped[str] = mapped_column(String(64), comment="疾病名称，如 急性胃肠炎")
    aliases: Mapped[str | None] = mapped_column(String(256), comment="别名，顿号分隔")
    dept_code: Mapped[str] = mapped_column(String(32), comment="首诊建议科室编码")
    intro: Mapped[str | None] = mapped_column(Text, comment="疾病简介")
    symptom_text: Mapped[str | None] = mapped_column(Text, comment="典型症状/表现（分条文本）")
    red_flag_text: Mapped[str | None] = mapped_column(Text, comment="该病相关警示表现")
    exam_text: Mapped[str | None] = mapped_column(Text, comment="建议检查方向")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    embedded: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否已向量化")

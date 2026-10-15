"""体检报告解读相关 ORM 模型。

- PhysicalReport：用户上传报告的元数据、解析正文、指标结构化结果与解读结论；
- LabReference：检验指标参考范围知识库（运营/医务维护，解读时确定性匹配，
  范围口径以该表与报告自带参考范围为准，LLM 不自行编范围）。
"""
from sqlalchemy import JSON, Boolean, Float, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, PkMixin, TimestampMixin


class PhysicalReport(Base, PkMixin, TimestampMixin):
    __tablename__ = "physical_report"
    __table_args__ = (
        UniqueConstraint("report_uuid", name="uk_physical_report_uuid"),
        Index("idx_physical_session", "session_uuid"),
    )

    report_uuid: Mapped[str] = mapped_column(String(40), comment="对外报告UUID")
    session_uuid: Mapped[str | None] = mapped_column(String(40), comment="上传时所在会话")
    file_name: Mapped[str] = mapped_column(String(255), comment="原始文件名")
    file_type: Mapped[str] = mapped_column(String(16), comment="扩展名，如 pdf/docx/png")
    file_path: Mapped[str] = mapped_column(String(512), comment="服务端存储相对路径")
    file_size: Mapped[int] = mapped_column(Integer, default=0, comment="文件字节数")
    parser: Mapped[str] = mapped_column(String(24), comment="解析器: pdf_text/pdf_ocr/docx/xlsx/image_ocr/text")
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    ocr_pages: Mapped[int] = mapped_column(Integer, default=0)
    parse_warnings: Mapped[list] = mapped_column(JSON, default=list, comment="解析提示（如只识别前N页）")
    parsed_text: Mapped[str] = mapped_column(Text, comment="真实抽取的报告纯文本（唯一事实源）")

    # 解读产物
    indicators: Mapped[list] = mapped_column(JSON, default=list, comment="结构化指标数组")
    abnormal_count: Mapped[int] = mapped_column(Integer, default=0, comment="异常指标数")
    analysis_md: Mapped[str | None] = mapped_column(Text, comment="解读结论 Markdown")
    model_used: Mapped[str | None] = mapped_column(String(128))


class LabReference(Base, PkMixin, TimestampMixin):
    __tablename__ = "lab_reference"
    __table_args__ = (
        UniqueConstraint("item_code", name="uk_lab_reference_code"),
        Index("idx_lab_ref_active", "active"),
    )

    item_code: Mapped[str] = mapped_column(String(48), comment="指标编码，如 GLU/WBC/ALT")
    name: Mapped[str] = mapped_column(String(64), comment="标准中文名，如 空腹血糖")
    aliases: Mapped[str | None] = mapped_column(String(512), comment="报告常见写法/别名，顿号分隔")
    category: Mapped[str] = mapped_column(String(32), comment="分类: 血常规/肝功能/肾功能/血脂/血糖/尿常规/其他")
    unit: Mapped[str | None] = mapped_column(String(32), comment="常用单位")
    sex_scope: Mapped[str] = mapped_column(
        String(8), default="ALL", comment="适用性别: ALL/M/F"
    )
    age_min: Mapped[float | None] = mapped_column(Float, nullable=True, comment="适用年龄下限(岁)，空为不限")
    age_max: Mapped[float | None] = mapped_column(Float, nullable=True, comment="适用年龄上限(岁)")
    ref_low: Mapped[float | None] = mapped_column(Float, nullable=True, comment="参考下限(数值型)")
    ref_high: Mapped[float | None] = mapped_column(Float, nullable=True, comment="参考上限(数值型)")
    ref_text: Mapped[str | None] = mapped_column(String(128), comment="非数值型参考（如 阴性/未见）")
    clinical_note: Mapped[str | None] = mapped_column(
        String(1024), comment="临床意义与升高/降低提示，供解读引用"
    )
    sort_no: Mapped[int] = mapped_column(Integer, default=100)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

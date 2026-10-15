"""HIS 真实表的只读 ORM 映射（字段名/类型严格按 information_schema 核对）。

- emr_patient_basic_info：一行 = 患者一次住院（visit_no 唯一）
- emr_blws_med_record：文书元数据（正文 content/original_content 也在该表，但实际为空）
- emr_blws_med_record_data：文书解析正文（按 med_record_id 关联）

只读用途，独立 Base，不参与平台库 create_all。
"""
from datetime import datetime

from sqlalchemy import JSON, BigInteger, DateTime, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class HisBase(DeclarativeBase):
    pass


class HisPatientVisit(HisBase):
    """emr_patient_basic_info：患者本次住院基本信息。"""

    __tablename__ = "emr_patient_basic_info"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    chart_no: Mapped[str | None] = mapped_column(String(32), comment="患者编号(多次住院不变)")
    visit_no: Mapped[str] = mapped_column(String(32), comment="本次住院编号(住院号)")
    pt_name: Mapped[str | None] = mapped_column(String(512), comment="姓名")
    in_times: Mapped[int | None] = mapped_column(Integer, comment="住院次数")
    sex: Mapped[int | None] = mapped_column(Integer, comment="1男 2女")
    birthdate: Mapped[datetime | None] = mapped_column(DateTime)
    age: Mapped[str | None] = mapped_column(String(16))
    id_number: Mapped[str | None] = mapped_column(String(32))
    admit_time: Mapped[datetime | None] = mapped_column(DateTime, comment="入院时间")
    in_dept_time: Mapped[datetime | None] = mapped_column(DateTime, comment="入科时间")
    bed: Mapped[str | None] = mapped_column(String(32))
    department_id: Mapped[str | None] = mapped_column(String(32))
    department_name: Mapped[str | None] = mapped_column(String(32), comment="当前科室")
    admit_department_name: Mapped[str | None] = mapped_column(String(32), comment="入院科室")
    ward_name: Mapped[str | None] = mapped_column(String(32))
    zz_physician_name: Mapped[str | None] = mapped_column(String(32), comment="主治医生")
    zg_physician_name: Mapped[str | None] = mapped_column(String(32), comment="主管医生")
    zy_physician_name: Mapped[str | None] = mapped_column(String(32), comment="住院医师")
    pre_discharge_time: Mapped[datetime | None] = mapped_column(DateTime)
    discharge_time: Mapped[datetime | None] = mapped_column(DateTime, comment="出院时间")
    inhospital_status: Mapped[int | None] = mapped_column(
        Integer, comment="0在院 1预出院 2已出院"
    )
    med_record_status: Mapped[int | None] = mapped_column(
        Integer, comment="0未提交 1已提交 2已审核 3已归档"
    )
    surgical_patient: Mapped[int | None] = mapped_column(Integer, comment="是否手术 1是0否")
    tag: Mapped[dict | None] = mapped_column(
        JSON, comment="病历标签JSON: 1死亡2输血3危重..."
    )
    zy_days: Mapped[int | None] = mapped_column(Integer, comment="住院天数")


class HisMedRecord(HisBase):
    """emr_blws_med_record：文书记录（元数据为主）。"""

    __tablename__ = "emr_blws_med_record"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    visit_no: Mapped[str] = mapped_column(String(32), index=True)
    chart_no: Mapped[str | None] = mapped_column(String(32))
    med_record_id: Mapped[str] = mapped_column(String(64), unique=True, comment="病历记录ID")
    pt_name: Mapped[str | None] = mapped_column(String(50))
    admit_time: Mapped[datetime | None] = mapped_column(DateTime)
    discharge_time: Mapped[datetime | None] = mapped_column(DateTime)
    main_type: Mapped[str | None] = mapped_column(String(255))
    record_type: Mapped[int | None] = mapped_column(Integer)
    record_type_name: Mapped[str | None] = mapped_column(String(32))
    sub_record_type: Mapped[str | None] = mapped_column(String(128))
    sub_record_type_name: Mapped[str | None] = mapped_column(String(128), comment="文书类型名")
    record_div_name: Mapped[str | None] = mapped_column(String(50))
    record_time: Mapped[datetime | None] = mapped_column(DateTime, comment="创建时间")
    update_time: Mapped[datetime | None] = mapped_column(DateTime)
    case_time: Mapped[datetime | None] = mapped_column(
        DateTime, comment="医生填写时间(时限检查依据)"
    )
    record_user_id: Mapped[str | None] = mapped_column(String(32))
    record_user_name: Mapped[str | None] = mapped_column(String(32), comment="书写人")
    content: Mapped[str | None] = mapped_column(Text)
    original_content: Mapped[str | None] = mapped_column(Text, comment="原文(主表兜底)")
    content_name: Mapped[str | None] = mapped_column(String(128), comment="文书名称")
    del_flag: Mapped[int | None] = mapped_column("del", Integer, comment="0有效 1作废")
    save_status: Mapped[int | None] = mapped_column(Integer, comment="0暂存 1提交")
    sign_physicians: Mapped[str | None] = mapped_column(String(255), comment="签名医生")
    sign_date: Mapped[datetime | None] = mapped_column(DateTime, comment="签名时间")


class HisMedRecordData(HisBase):
    """emr_blws_med_record_data：文书解析正文。

    注意：该表由 HIS ETL 维护，结构曾发生过变更（original_content 列已被移除），
    正文只取 content；主表 emr_blws_med_record 仍保留 content/original_content 作兜底。
    """

    __tablename__ = "emr_blws_med_record_data"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    visit_no: Mapped[str] = mapped_column(String(32), index=True)
    med_record_id: Mapped[str] = mapped_column(String(64), index=True)
    record_type: Mapped[int | None] = mapped_column(Integer)
    content: Mapped[str | None] = mapped_column(Text, comment="解析原文(纯文本)")
    update_time: Mapped[datetime | None] = mapped_column(DateTime)

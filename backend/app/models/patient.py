"""患者与住院就诊：平台以"患者 + 一次住院"为核心业务对象。"""
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, PkMixin, TimestampMixin


class Patient(Base, PkMixin, TimestampMixin):
    __tablename__ = "patient"
    __table_args__ = (Index("idx_patient_no", "patient_no", unique=True),)

    patient_no: Mapped[str] = mapped_column(String(64), comment="患者病案号")
    name: Mapped[str | None] = mapped_column(String(64), comment="姓名")
    gender: Mapped[str | None] = mapped_column(String(16), comment="性别")
    birth_date: Mapped[date | None] = mapped_column(Date, comment="出生日期")
    id_card: Mapped[str | None] = mapped_column(String(32), comment="身份证号")
    phone: Mapped[str | None] = mapped_column(String(32), comment="联系电话")

    admissions: Mapped[list["Admission"]] = relationship(back_populates="patient")


class Admission(Base, PkMixin, TimestampMixin):
    """一次住院就诊（一次 in-hospital stay），质检按此聚合全部文书。"""

    __tablename__ = "admission"
    __table_args__ = (
        Index("idx_admission_no", "admission_no", unique=True),
        Index("idx_patient_admit", "patient_id", "admit_time"),
    )

    patient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("patient.id"), comment="患者ID"
    )
    admission_no: Mapped[str] = mapped_column(String(64), comment="住院号")
    dept: Mapped[str | None] = mapped_column(String(128), comment="入院科室")
    ward: Mapped[str | None] = mapped_column(String(64), comment="病区")
    bed_no: Mapped[str | None] = mapped_column(String(32), comment="床号")
    attending_doctor: Mapped[str | None] = mapped_column(String(64), comment="主治医生")
    admit_time: Mapped[datetime | None] = mapped_column(DateTime, comment="入院时间")
    discharge_time: Mapped[datetime | None] = mapped_column(DateTime, comment="出院时间")
    status: Mapped[str] = mapped_column(
        String(16), default="in_hospital", comment="住院状态: in_hospital/discharged"
    )

    patient: Mapped["Patient"] = relationship(back_populates="admissions")

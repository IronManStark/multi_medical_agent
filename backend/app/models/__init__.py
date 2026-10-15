"""导入全部 ORM 模型，便于 Base.metadata.create_all 与 Alembic 发现。"""
from app.models.base import Base, TimestampMixin
from app.models.chat_session import ChatMessage, ChatSession
from app.models.clinical import (
    ClinDepartment,
    ClinDisease,
    ClinInterviewTemplate,
    ClinRedFlag,
    ClinSymptomRoute,
)
from app.models.medical_document import MedicalDocument
from app.models.patient import Admission, Patient
from app.models.physical_report import LabReference, PhysicalReport
from app.models.qc_report import QcReport, QcReportFinding
from app.models.regulation import QcRegulationRule

__all__ = [
    "Base",
    "TimestampMixin",
    "Patient",
    "Admission",
    "MedicalDocument",
    "ChatSession",
    "ChatMessage",
    "QcRegulationRule",
    "QcReport",
    "QcReportFinding",
    "ClinDepartment",
    "ClinRedFlag",
    "ClinSymptomRoute",
    "ClinInterviewTemplate",
    "ClinDisease",
    "PhysicalReport",
    "LabReference",
]

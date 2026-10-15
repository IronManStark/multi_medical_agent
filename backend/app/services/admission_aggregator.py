"""住院级数据聚合：一次性取出"患者 + 一次住院"的全部文书与临床数据。

这是病历质检 Agent 的核心输入边界 —— 不是对单份文书独立检查，
而是把本次住院期间的所有文书（正文在 ES）+ 元数据（在 MySQL）聚合成 bundle。
"""
import logging
from dataclasses import asdict, dataclass

from sqlalchemy import select

from app.infra.elasticsearch import es_client
from app.infra.mysql import SessionFactory
from app.models.medical_document import MedicalDocument
from app.models.patient import Admission, Patient

logger = logging.getLogger(__name__)


@dataclass
class DocumentBundle:
    doc_id: int
    doc_type: str
    doc_title: str | None
    status: str
    authored_at: str | None
    content: str | None  # 来自 ES；ES 不可用时为 None


@dataclass
class AdmissionBundle:
    patient: dict
    admission: dict
    documents: list[DocumentBundle]
    es_available: bool


class AdmissionAggregator:
    async def build_bundle(self, admission_id: int) -> AdmissionBundle | None:
        async with SessionFactory() as session:
            admission = await session.get(Admission, admission_id)
            if admission is None:
                return None
            patient = await session.get(Patient, admission.patient_id)
            docs = (
                (
                    await session.execute(
                        select(MedicalDocument)
                        .where(MedicalDocument.admission_id == admission_id)
                        .order_by(MedicalDocument.authored_at)
                    )
                )
                .scalars()
                .all()
            )

            doc_bundles: list[DocumentBundle] = []
            es_ok = True
            for doc in docs:
                content = None
                if doc.es_doc_id:
                    try:
                        body = await es_client.get(index=doc.es_index, id=doc.es_doc_id)
                        content = body["_source"].get("content")
                    except Exception as exc:  # noqa: BLE001
                        es_ok = False
                        logger.warning("文书正文获取失败 doc_id=%s: %s", doc.id, exc)
                doc_bundles.append(
                    DocumentBundle(
                        doc_id=doc.id,
                        doc_type=doc.doc_type,
                        doc_title=doc.doc_title,
                        status=doc.status,
                        authored_at=doc.authored_at.isoformat() if doc.authored_at else None,
                        content=content,
                    )
                )

        return AdmissionBundle(
            patient={
                "patient_id": patient.id if patient else None,
                "patient_no": patient.patient_no if patient else None,
                "name": patient.name if patient else None,
                "gender": patient.gender if patient else None,
            },
            admission={
                "admission_id": admission.id,
                "admission_no": admission.admission_no,
                "dept": admission.dept,
                "ward": admission.ward,
                "attending_doctor": admission.attending_doctor,
                "admit_time": admission.admit_time.isoformat() if admission.admit_time else None,
                "discharge_time": (
                    admission.discharge_time.isoformat() if admission.discharge_time else None
                ),
                "status": admission.status,
            },
            documents=doc_bundles,
            es_available=es_ok,
        )

    @staticmethod
    def to_dict(bundle: AdmissionBundle) -> dict:
        return asdict(bundle)

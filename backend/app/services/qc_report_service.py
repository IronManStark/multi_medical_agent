"""质检报告持久化与查询服务。"""
import uuid

from sqlalchemy import func, select

from app.infra.mysql import SessionFactory
from app.models.qc_report import QcReport, QcReportFinding
from app.models.regulation import QcRegulationRule
from app.services.qc_scoring import score_findings


async def get_rule_maps() -> tuple[dict[str, float], dict[str, bool]]:
    """读取知识库官方条文的分值与否决标记（仅生效条文）。"""
    async with SessionFactory() as session:
        rows = (
            await session.execute(
                select(
                    QcRegulationRule.rule_code,
                    QcRegulationRule.score_weight,
                    QcRegulationRule.is_veto,
                ).where(QcRegulationRule.active == True)  # noqa: E712
            )
        ).all()
    weights = {code: float(w) for code, w, _ in rows if w is not None}
    vetos = {code: bool(v) for code, _, v in rows}
    return weights, vetos


async def persist_report(
    *,
    session_uuid: str | None,
    bundle: dict,
    deterministic_findings: list[dict],
    semantic_findings: list[dict],
    summary: str | None,
    report_md: str,
    plan: dict | None,
    model_used: str | None,
    pre_scored=None,
) -> QcReport:
    import json

    v = bundle["visit"]

    # 统一问题字典：确定性预检 + LLM 语义问题
    unified: list[dict] = []
    for f in deterministic_findings:
        unified.append(
            {
                "source": "deterministic",
                "severity": f.get("severity", "C"),
                "rule_code": f.get("rule_code"),
                "dimension": _dimension_of_rule(f.get("rule_code")),
                "doc_name": f.get("doc_name"),
                "title": f.get("type"),
                "detail": f.get("message"),
                "suggestion": None,
                "veto": False,
            }
        )
    for f in semantic_findings:
        unified.append({"source": "llm", **f})

    if pre_scored is not None:
        result = pre_scored
    else:
        weights, vetos = await get_rule_maps()
        result = score_findings(unified, weights, vetos)

    async with SessionFactory() as session:
        report = QcReport(
            report_uuid=uuid.uuid4().hex,
            session_uuid=session_uuid,
            visit_no=v["visit_no"],
            chart_no=v.get("chart_no"),
            patient_name=v.get("patient_name"),
            department=v.get("department"),
            admit_time=v.get("admit_time"),
            discharge_time=v.get("discharge_time"),
            document_total=bundle.get("document_total"),
            score=result.score,
            grade=result.grade,
            veto=result.veto,
            summary=summary,
            report_md=report_md,
            plan_json=json.dumps(plan, ensure_ascii=False) if plan else None,
            model_used=model_used,
        )
        session.add(report)
        await session.commit()
        await session.refresh(report)

        session.add_all(
            [
                QcReportFinding(
                    report_id=report.id,
                    source=s.source,
                    severity=s.severity,
                    rule_code=s.rule_code,
                    dimension=s.dimension,
                    doc_name=s.doc_name,
                    title=s.title,
                    detail=s.detail,
                    suggestion=s.suggestion,
                    deduction=s.deduction,
                    veto=s.veto,
                )
                for s in result.findings
            ]
        )
        await session.commit()
        return report


def _dimension_of_rule(rule_code: str | None) -> str | None:
    if not rule_code:
        return None
    mapping = {
        "WB-007": "timeliness",
        "WB-008": "timeliness",
        "WB-022-3": "timeliness",
        "WB-020": "timeliness",
        "WB-022-6": "timeliness",
        "WB-016": "completeness",
    }
    return mapping.get(rule_code)


async def list_reports(visit_no: str | None, page: int, page_size: int) -> dict:
    async with SessionFactory() as session:
        stmt = select(QcReport)
        count_stmt = select(func.count()).select_from(QcReport)
        if visit_no:
            stmt = stmt.where(QcReport.visit_no == visit_no)
            count_stmt = count_stmt.where(QcReport.visit_no == visit_no)
        total = (await session.execute(count_stmt)).scalar_one()
        rows = (
            (
                await session.execute(
                    stmt.order_by(QcReport.id.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        items = [
            {
                "id": r.id,
                "report_uuid": r.report_uuid,
                "visit_no": r.visit_no,
                "patient_name": r.patient_name,
                "department": r.department,
                "document_total": r.document_total,
                "score": float(r.score),
                "grade": r.grade,
                "veto": r.veto,
                "summary": r.summary,
                "model_used": r.model_used,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    return {"total": total, "page": page, "page_size": page_size, "items": items}


async def get_report_detail(report_uuid: str) -> dict | None:
    async with SessionFactory() as session:
        report = (
            (
                await session.execute(
                    select(QcReport).where(QcReport.report_uuid == report_uuid)
                )
            )
            .scalars()
            .first()
        )
        if report is None:
            return None
        findings = (
            await session.execute(
                select(QcReportFinding)
                .where(QcReportFinding.report_id == report.id)
                .order_by(QcReportFinding.source, QcReportFinding.severity)
            )
        ).scalars().all()
        import json

        return {
            "report_uuid": report.report_uuid,
            "visit_no": report.visit_no,
            "chart_no": report.chart_no,
            "patient_name": report.patient_name,
            "department": report.department,
            "admit_time": report.admit_time,
            "discharge_time": report.discharge_time,
            "document_total": report.document_total,
            "score": float(report.score),
            "grade": report.grade,
            "veto": report.veto,
            "summary": report.summary,
            "report_md": report.report_md,
            "plan": json.loads(report.plan_json) if report.plan_json else None,
            "model_used": report.model_used,
            "created_at": report.created_at.isoformat() if report.created_at else None,
            "findings": [
                {
                    "source": f.source,
                    "severity": f.severity,
                    "rule_code": f.rule_code,
                    "dimension": f.dimension,
                    "doc_name": f.doc_name,
                    "title": f.title,
                    "detail": f.detail,
                    "suggestion": f.suggestion,
                    "deduction": float(f.deduction),
                    "veto": f.veto,
                }
                for f in findings
            ],
        }

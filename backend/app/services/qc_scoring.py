from dataclasses import dataclass

DEFAULT_DEDUCTION = {"A": 10.0, "B": 5.0, "C": 2.0}

GRADE_A = "甲级"
GRADE_B = "乙级"
GRADE_C = "丙级"


@dataclass
class ScoredFinding:
    source: str
    severity: str
    rule_code: str | None
    dimension: str | None
    doc_name: str | None
    title: str | None
    detail: str
    suggestion: str | None
    deduction: float
    veto: bool


@dataclass
class ScoreResult:
    score: float
    grade: str
    veto: bool
    findings: list[ScoredFinding]
    veto_count: int
    dedup_removed: int


def grade_for(score: float, veto: bool) -> str:
    if veto or score < 80:
        return GRADE_C
    if score < 90:
        return GRADE_B
    return GRADE_A


def _dedup_key(f: dict) -> str:
    if f.get("rule_code"):
        return f"rule:{f['rule_code']}"
    return f"sig:{(f.get('doc_name') or '')}|{(f.get('title') or f.get('detail') or '')[:30]}"


def score_findings(raw_findings: list[dict], rule_weights: dict[str, float] | None = None,
                   rule_veto: dict[str, bool] | None = None) -> ScoreResult:
    rule_weights = rule_weights or {}
    rule_veto = rule_veto or {}

    seen: set[str] = set()
    deduped: list[dict] = []
    dedup_removed = 0
    for f in raw_findings:
        key = _dedup_key(f)
        if key in seen:
            dedup_removed += 1
            continue
        seen.add(key)
        deduped.append(f)

    scored: list[ScoredFinding] = []
    normal_deduction = 0.0
    veto_count = 0

    for f in deduped:
        severity = (f.get("severity") or "C").upper()
        if severity not in DEFAULT_DEDUCTION:
            severity = "C"
        rule_code = f.get("rule_code")
        if f.get("veto") is not None:
            is_veto = bool(f.get("veto"))
        elif rule_code in rule_veto:
            is_veto = rule_veto[rule_code]
        else:
            is_veto = severity == "A"

        if is_veto:
            deduction = 10.0
        elif rule_code in rule_weights and not rule_veto.get(rule_code):
            deduction = float(rule_weights[rule_code])
        elif f.get("deduction"):
            deduction = float(f["deduction"])
        else:
            deduction = DEFAULT_DEDUCTION[severity]

        if is_veto:
            veto_count += 1
            deduction = 10.0
        else:
            normal_deduction += deduction

        scored.append(
            ScoredFinding(
                source=f.get("source", "llm"),
                severity="A" if is_veto else severity,
                rule_code=rule_code,
                dimension=f.get("dimension"),
                doc_name=f.get("doc_name"),
                title=f.get("title"),
                detail=f.get("detail") or f.get("message") or "",
                suggestion=f.get("suggestion"),
                deduction=deduction,
                veto=is_veto,
            )
        )

    total_deduction = normal_deduction + (10.0 if veto_count else 0.0)
    score = max(0.0, round(100.0 - total_deduction, 1))
    return ScoreResult(
        score=score,
        grade=grade_for(score, veto_count > 0),
        veto=veto_count > 0,
        findings=scored,
        veto_count=veto_count,
        dedup_removed=dedup_removed,
    )

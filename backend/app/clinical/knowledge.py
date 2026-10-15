"""诊疗知识加载与确定性规则引擎。

- 红旗急症规则：组内 AND（空格）、组间 OR（|）；
- 症状→科室路由：关键词/别名包含即得分，取优先级最高者；
- 问诊模板：按主诉关键词选模板（ALL 为通用基线），计算病史缺口；
- 全量读取后做短 TTL 内存缓存，规则库维护后最多 60 秒自动生效，也可手动刷新。
"""
import logging
import time
from dataclasses import dataclass, field

from sqlalchemy import select

from app.infra.mysql import SessionFactory
from app.models.clinical import (
    ClinDepartment,
    ClinDisease,
    ClinInterviewTemplate,
    ClinRedFlag,
    ClinSymptomRoute,
)

logger = logging.getLogger(__name__)

CACHE_TTL = 60.0


@dataclass
class RedFlagRule:
    rule_code: str
    title: str
    level: str
    groups: list[list[str]]   # 组内 AND；任一组全命中即触发
    advice: str
    dept_hint: str | None


@dataclass
class RouteRule:
    keyword: str
    terms: list[str]          # 主词 + 别名
    dept_code: str
    priority: int


@dataclass
class TemplateField:
    scope_keyword: str
    field_code: str
    field_label: str
    ask_prompt: str
    required: bool
    sort_no: int


@dataclass
class KnowledgeBundle:
    loaded_at: float = field(default_factory=time.time)
    departments: dict[str, ClinDepartment] = field(default_factory=dict)
    red_flags: list[RedFlagRule] = field(default_factory=list)
    routes: list[RouteRule] = field(default_factory=list)
    templates: list[TemplateField] = field(default_factory=list)
    diseases: list[ClinDisease] = field(default_factory=list)

    def dept_name(self, code: str | None) -> str | None:
        dept = self.departments.get(code or "")
        return dept.name if dept else None


_bundle: KnowledgeBundle | None = None


def reset_cache() -> None:
    global _bundle
    _bundle = None


async def get_knowledge(force: bool = False) -> KnowledgeBundle:
    global _bundle
    if _bundle is not None and not force and time.time() - _bundle.loaded_at < CACHE_TTL:
        return _bundle

    bundle = KnowledgeBundle()
    try:
        async with SessionFactory() as session:
            dept_rows = (await session.execute(
                select(ClinDepartment).where(ClinDepartment.active == True)  # noqa: E712
            )).scalars().all()
            bundle.departments = {d.dept_code: d for d in dept_rows}

            rf_rows = (await session.execute(
                select(ClinRedFlag)
                .where(ClinRedFlag.active == True)  # noqa: E712
                .order_by(ClinRedFlag.level, ClinRedFlag.sort_no)
            )).scalars().all()
            for r in rf_rows:
                groups = _parse_groups(r.keyword_groups)
                if groups:
                    bundle.red_flags.append(
                        RedFlagRule(
                            rule_code=r.rule_code, title=r.title, level=r.level,
                            groups=groups, advice=r.advice, dept_hint=r.dept_hint,
                        )
                    )

            rt_rows = (await session.execute(
                select(ClinSymptomRoute).where(ClinSymptomRoute.active == True)  # noqa: E712
            )).scalars().all()
            for r in rt_rows:
                terms = _split_terms(r.symptom_keyword, r.aliases)
                if terms:
                    bundle.routes.append(
                        RouteRule(keyword=r.symptom_keyword, terms=terms,
                                  dept_code=r.dept_code, priority=r.priority)
                    )

            tpl_rows = (await session.execute(
                select(ClinInterviewTemplate)
                .where(ClinInterviewTemplate.active == True)  # noqa: E712
                .order_by(ClinInterviewTemplate.scope_keyword, ClinInterviewTemplate.sort_no)
            )).scalars().all()
            bundle.templates = [
                TemplateField(
                    scope_keyword=t.scope_keyword, field_code=t.field_code,
                    field_label=t.field_label, ask_prompt=t.ask_prompt,
                    required=bool(t.required), sort_no=t.sort_no,
                )
                for t in tpl_rows
            ]

            disease_rows = (await session.execute(
                select(ClinDisease).where(ClinDisease.active == True)  # noqa: E712
            )).scalars().all()
            bundle.diseases = list(disease_rows)
    except Exception as exc:  # noqa: BLE001
        # 知识库未初始化/不可用时不阻断对话：保留空规则集，由上层走纯 LLM 降级
        logger.warning("诊疗知识加载失败，使用空规则集降级: %s", exc)
        if _bundle is not None:
            return _bundle

    _bundle = bundle
    logger.info(
        "诊疗知识已加载：科室 %d / 红旗 %d / 路由 %d / 模板字段 %d / 疾病 %d",
        len(bundle.departments), len(bundle.red_flags), len(bundle.routes),
        len(bundle.templates), len(bundle.diseases),
    )
    return bundle


def _split_terms(main: str | None, aliases: str | None) -> list[str]:
    import re
    raw = [main or ""] + re.split(r"[、,，/；;]", aliases or "")
    return [t.strip() for t in raw if t and t.strip()]


def _parse_groups(raw: str | None) -> list[list[str]]:
    """`胸痛 AND 大汗|压榨样 AND 胸痛` → [['胸痛','大汗'], ['压榨样','胸痛']]。

    兼容中文顿号分隔的组；组内允许用 AND/空格/逗号连接。
    """
    if not raw:
        return []
    groups: list[list[str]] = []
    for chunk in raw.replace("｜", "|").split("|"):
        terms = [t.strip() for t in chunk.replace("AND", " ").replace("and", " ")
                 .replace("，", " ").replace("、", " ").split() if t.strip()]
        # 无 AND 的整串也视为一个词
        if not terms and chunk.strip():
            terms = [chunk.strip()]
        if terms:
            groups.append(terms)
    return groups


# ---------------------------------------------------------------- 匹配器

# 规则多为规范术语，用户常用口语；命中时把口语说法等价到规范术语（仅扩展高频安全词）
_COLLOQUIAL_MAP: dict[str, tuple[str, ...]] = {
    "腹泻": ("拉肚子", "拉稀", "跑肚"),
    "胸痛": ("心口疼", "胸口疼", "胸口痛"),
    "呼吸困难": ("喘不上气", "上不来气", "喘不过气"),
    "意识不清": ("叫不醒", "喊不应", "迷迷糊糊"),
    "抽搐": ("抽风", "抽筋样发作"),
    "阴道": ("下身", "下面出血"),
}


def _term_present(term: str, text: str) -> bool:
    if term in text:
        return True
    return any(syn in text for syn in _COLLOQUIAL_MAP.get(term, ()))


_NEGATION_CHARS = set("没无未否非")


def _term_positively_present(term: str, text: str) -> bool:
    """B 级规则用：要求至少一次命中不被近邻否定词修饰。

    处理"没便血""无呕血""不发热""否认胸痛"等陈述，避免把否认病史误报为风险。
    """
    candidates = [term, *_COLLOQUIAL_MAP.get(term, ())]
    for cand in candidates:
        start = 0
        while True:
            idx = text.find(cand, start)
            if idx < 0:
                break
            window = text[max(0, idx - 2):idx]
            if not any(ch in _NEGATION_CHARS for ch in window):
                return True
            start = idx + len(cand)
    return False


def match_red_flags(text: str, bundle: KnowledgeBundle) -> list[RedFlagRule]:
    """返回命中的红旗规则。

    - A 级（立即急诊）：宁枉勿纵，出现关键词即命中，不做否定词排除；
    - B 级（高危警示）：剔除"没/无/未/否认"修饰下的命中，减少误报噪音。
    """
    if not text:
        return []
    hits = []
    for rule in bundle.red_flags:
        checker = _term_present if rule.level == "A" else _term_positively_present
        for group in rule.groups:
            if group and all(checker(term, text) for term in group):
                hits.append(rule)
                break
    return hits


def route_departments(text: str, bundle: KnowledgeBundle, top_k: int = 3) -> list[dict]:
    """按症状路由规则给出科室候选（优先级降序，同分按命中词长度）。

    返回 [{"dept_code", "priority", "matched": 命中词}]，已按科室去重。
    """
    scored: dict[str, dict] = {}
    for rule in bundle.routes:
        matched_term = next((t for t in rule.terms if t in text), None)
        if not matched_term:
            continue
        score = rule.priority * 100 + len(matched_term)
        prev = scored.get(rule.dept_code)
        if prev is None or score > prev["_score"]:
            scored[rule.dept_code] = {
                "dept_code": rule.dept_code,
                "priority": rule.priority,
                "matched": matched_term,
                "_score": score,
            }
    ordered = sorted(scored.values(), key=lambda x: x["_score"], reverse=True)[:top_k]
    for item in ordered:
        item.pop("_score", None)
    return ordered


def select_template_fields(chief_text: str, bundle: KnowledgeBundle) -> list[TemplateField]:
    """按主诉选模板字段：ALL 基线 + 首个命中的专科主诉模板（字段去重，保序）。"""
    fields = [f for f in bundle.templates if f.scope_keyword == "ALL"]
    seen_scopes = {"ALL"}
    for f in bundle.templates:
        if f.scope_keyword in seen_scopes:
            continue
        if f.scope_keyword and f.scope_keyword in chief_text:
            fields.append(f)
            seen_scopes.add(f.scope_keyword)
    # 同字段码去重（专科模板优先）
    deduped: dict[str, TemplateField] = {}
    for f in fields:
        deduped.setdefault(f.field_code, f)
    return sorted(deduped.values(), key=lambda f: f.sort_no)

"""检验指标参考范围知识库：缓存加载、指标名匹配、数值/定性结果判读。

判读口径（确定性闸门）：
- 指标是否异常一律由本模块用"报告自带参考范围 → 库内参考范围"计算，LLM 只做解读文案；
- 报告打印的参考范围优先（不同医院试剂口径不同），解析不出数值区间时再查库；
- 同指标存在性别/年龄多行且患者性别未知时，取并集区间（宁松勿紧，避免误报异常）；
- 定性结果（阴性/阳性）按 ref_text 判读；无法判读返回 unknown，由 LLM 谨慎表述。
"""
import logging
import re
import time
from dataclasses import dataclass

from sqlalchemy import select

from app.infra.mysql import SessionFactory
from app.models.physical_report import LabReference

logger = logging.getLogger(__name__)

CACHE_TTL = 120.0


@dataclass
class RefRange:
    low: float | None
    high: float | None
    ref_text: str | None
    unit: str | None
    clinical_note: str | None
    matched_name: str
    source: str          # report（报告自带） | kb（参考库）

    def abnormal_with(self, value: float) -> str | None:
        if self.low is not None and value < self.low:
            return "low"
        if self.high is not None and value > self.high:
            return "high"
        return "normal"


_bundle: tuple[float, list[LabReference]] | None = None


def reset_cache() -> None:
    global _bundle
    _bundle = None


async def _load() -> list[LabReference]:
    global _bundle
    if _bundle is not None and time.time() - _bundle[0] < CACHE_TTL:
        return _bundle[1]
    try:
        async with SessionFactory() as session:
            rows = list((await session.execute(
                select(LabReference).where(LabReference.active == True)  # noqa: E712
                .order_by(LabReference.category, LabReference.sort_no)
            )).scalars().all())
    except Exception as exc:  # noqa: BLE001
        logger.warning("参考范围库加载失败，仅使用报告自带范围: %s", exc)
        rows = _bundle[1] if _bundle else []
    _bundle = (time.time(), rows)
    return rows


def _norm_name(name: str) -> str:
    if not name:
        return ""
    # 去空白、星号、括号注释（保留中文/英文/希腊字母主体）
    return re.sub(r"[\s\*#△▲↑↓]+", "", name).strip()


async def match_references(name: str, sex: str | None = None) -> list[LabReference]:
    """按指标名找库内参考行：标准名精确 → 别名整词 → 名称互相包含。"""
    rows = await _load()
    target = _norm_name(name)
    if not target:
        return []

    exact, alias, fuzzy = [], [], []
    for r in rows:
        names = [r.name, *(r.aliases or "").replace("，", "、").split("、")]
        names = [_norm_name(n) for n in names if n]
        if target in names:
            exact.append(r)
        elif any(target in n or n in target for n in names if len(n) >= 2):
            if r.name in name or any(a and a in name for a in (r.aliases or "").split("、")):
                alias.append(r)
            else:
                fuzzy.append(r)
    candidates = exact or alias or fuzzy
    if sex:
        scoped = [r for r in candidates if r.sex_scope == "ALL" or r.sex_scope == sex.upper()]
        if scoped:
            candidates = scoped
    return candidates[:4]


def parse_numeric_value(raw: str) -> tuple[float | None, str | None]:
    """从 '5.8↑'、'<0.1'、'阴性'、'1:32' 等抽取主数值，返回 (数值, 箭头提示)。"""
    if raw is None:
        return None, None
    text = str(raw).strip()
    arrow = None
    if "↑" in text or "偏高" in text:
        arrow = "high"
    if "↓" in text or "偏低" in text:
        arrow = "low"
    m = re.search(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
    return (float(m.group()) if m else None), arrow


def parse_range_text(raw: str) -> tuple[float | None, float | None]:
    """解析报告自带参考范围：3.5-9.5 / 3.9~6.1 / <5.2 / ≥120。"""
    if not raw:
        return None, None
    text = str(raw).replace("＜", "<").replace("＞", ">").replace("－", "-").replace("—", "-")
    pair = re.search(r"(\d+(?:\.\d+)?)\s*[-~～至]\s*(\d+(?:\.\d+)?)", text)
    if pair:
        return float(pair.group(1)), float(pair.group(2))
    low = re.search(r"[>≥]\s*(\d+(?:\.\d+)?)", text)
    high = re.search(r"[<≤]\s*(\d+(?:\.\d+)?)", text)
    return (float(low.group(1)), None) if low else (None, float(high.group(1))) if high else (None, None)


_POSITIVE_TOKENS = ("阳性", "+", "++", "+++")
_NEGATIVE_TOKENS = ("阴性", "-", "正常", "未见", "无")


def _qualitative_status(value_text: str, ref_text: str | None) -> str | None:
    v = str(value_text)
    # 明显数值型不走定性
    if parse_numeric_value(v)[0] is not None and not re.search(r"[阴阳]性", v):
        return None
    if any(tok in v for tok in ("阳性", "++")) or re.search(r"(?<![\d.])\+{1,3}(?!\d)", v):
        positive_expected = bool(ref_text and "阳" in ref_text)
        return "normal" if positive_expected else "abnormal"
    if any(tok in v for tok in ("阴性", "正常", "未见")) or re.search(r"(?<![\d.])\-{1,3}(?![\d])", v):
        negative_expected = not ref_text or "阴" in ref_text or "正常" in ref_text or "无" in ref_text
        return "normal" if negative_expected else "abnormal"
    return None


async def evaluate_indicator(
    name: str,
    value_text: str,
    printed_ref: str | None = None,
    unit: str | None = None,
    sex: str | None = None,
) -> RefRange | None:
    """综合"报告自带范围 + 参考库"给出最终采用的参考区间（状态由调用方计算）。"""
    # 1) 报告自带数值范围优先
    low, high = parse_range_text(printed_ref or "")
    if low is not None or high is not None:
        return RefRange(low, high, printed_ref, unit, None, name, "report")

    # 2) 库内匹配；多性别行取并集区间
    refs = await match_references(name, sex=sex)
    if refs:
        numeric = [r for r in refs if r.ref_low is not None or r.ref_high is not None]
        if numeric:
            lows = [r.ref_low for r in numeric if r.ref_low is not None]
            highs = [r.ref_high for r in numeric if r.ref_high is not None]
            chosen = numeric[0]
            return RefRange(
                low=min(lows) if lows else None,
                high=max(highs) if highs else None,
                ref_text=chosen.ref_text, unit=chosen.unit or unit,
                clinical_note=chosen.clinical_note, matched_name=chosen.name, source="kb",
            )
        chosen = refs[0]
        return RefRange(None, None, chosen.ref_text, chosen.unit or unit,
                        chosen.clinical_note, chosen.name, "kb")

    # 3) 只剩报告自带的定性文本
    if printed_ref:
        return RefRange(None, None, printed_ref, unit, None, name, "report")
    return None


async def judge_indicator(
    name: str, value_text: str, printed_ref: str | None = None,
    unit: str | None = None, sex: str | None = None,
) -> dict:
    """完整判读一个指标，返回供结构化存储/前端展示/LLM 引用的结果。"""
    value, arrow = parse_numeric_value(value_text)
    ref = await evaluate_indicator(name, value_text, printed_ref, unit, sex)

    status = "unknown"
    if value is not None and ref is not None and (ref.low is not None or ref.high is not None):
        status = ref.abnormal_with(value) or "normal"
    else:
        qual = _qualitative_status(value_text, ref.ref_text if ref else printed_ref)
        if qual:
            status = qual

    # 报告自带箭头只在区间无法判读时作为兜底参考（不覆盖确定性计算）
    if status == "unknown" and arrow:
        status = arrow

    return {
        "name": name,
        "value": str(value_text).strip()[:64],
        "numeric_value": value,
        "unit": unit,
        "printed_ref": printed_ref,
        "status": status,  # high/low/normal/abnormal/unknown
        "ref_low": ref.low if ref else None,
        "ref_high": ref.high if ref else None,
        "ref_text": ref.ref_text if ref else None,
        "ref_source": ref.source if ref else None,
        "matched_name": ref.matched_name if ref else None,
        "clinical_note": ref.clinical_note if ref else None,
    }

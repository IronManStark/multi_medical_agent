"""药品说明书明细表（kg_medicine_detail）的段落口径与文本清洗。

源表按「一药多行」存储：每个 entity_id（药品实体）对应约 34 个属性段，
type 为段落枚举、name 为段落中文名、value 为带 HTML 的正文。
本模块统一：
1. type → 规范化段码/中文名（消费方只认段码，不依赖源表 name）；
2. HTML 标签剥离与实体还原（&beta; → β 等）；
3. 面向向量化的「一药一文本」语义拼装；
4. 咨询焦点（focus）→ 段落集合映射。
"""
import html
import re

# type 枚举 → (段码, 中文名)。None 行仅为英文简称占位，不纳入。
SECTION_CATALOG: dict[int, tuple[str, str]] = {
    1: ("generic_name", "通用名"),
    2: ("trade_names", "商品名"),
    3: ("english_name", "英文名称"),
    4: ("pinyin", "汉语拼音"),
    5: ("intro", "简介"),
    6: ("drug_type", "药品类型"),
    7: ("category_path", "药品分类"),
    8: ("drug_hierarchy", "药品层次"),
    9: ("price", "参考价格"),
    10: ("insurance", "医保类型"),
    11: ("rx_type", "处方类型"),
    12: ("ingredients", "成分"),
    13: ("properties", "性状"),
    14: ("identification", "鉴别"),
    15: ("inspection", "检查"),
    16: ("assay", "含量测定"),
    17: ("indications", "适应病症"),
    18: ("spec", "规格"),
    19: ("dosage_form", "剂型"),
    20: ("route", "给药途径"),
    21: ("dosage", "用法用量"),
    22: ("adverse", "不良反应"),
    23: ("contraindication", "禁忌"),
    24: ("caution", "注意事项"),
    25: ("interaction", "药物相互作用"),
    26: ("overdose", "药物过量"),
    27: ("pharmacology", "药理作用"),
    28: ("toxicology", "毒理作用"),
    29: ("pharmacokinetics", "药代动力学"),
    30: ("storage", "贮藏方法"),
    31: ("expiry", "有效期"),
    32: ("standard", "执行标准"),
    33: ("guideline", "临床应用及指南"),
}

TYPE_BY_CODE: dict[str, int] = {code: t for t, (code, _) in SECTION_CATALOG.items()}
SECTION_LABEL: dict[str, str] = {code: label for code, label in SECTION_CATALOG.values()}

# 患者用药咨询的高价值段（药学检验类段落不进对话上下文，避免噪声与 token 浪费）
PATIENT_FACING_SECTIONS = [
    "intro", "drug_type", "category_path", "price", "insurance", "rx_type",
    "ingredients", "indications", "spec", "dosage_form", "route", "dosage",
    "adverse", "contraindication", "caution", "interaction", "overdose",
    "pharmacology", "storage", "expiry", "guideline",
]

# 咨询焦点 → 需要回表带出的段（按重要性排序；intro 恒带，兼作"该药品是否有正文"判据）
FOCUS_SECTIONS: dict[str, list[str]] = {
    "dosage": ["dosage", "route", "spec", "dosage_form", "caution", "indications", "intro"],
    "adverse": ["adverse", "caution", "overdose", "intro"],
    "contraindication": ["contraindication", "caution", "rx_type", "intro"],
    "caution": ["caution", "contraindication", "adverse", "intro"],
    "interaction": ["interaction", "adverse", "caution", "intro"],
    "price": ["price", "insurance", "rx_type", "spec", "intro"],
    "indications": ["indications", "intro", "guideline", "dosage"],
    "ingredients": ["ingredients", "pharmacology", "properties", "intro"],
    "storage": ["storage", "expiry", "intro"],
    "general": ["intro", "indications", "dosage", "contraindication", "caution", "adverse"],
}

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"[ \t　]+")
_BLANK_LINE_RE = re.compile(r"\n{3,}")


def clean_rich_text(raw: str | None) -> str:
    """把说明书 HTML 正文转成紧凑纯文本：

    - <p>/<br> 块级标签转换行，其余标签直接剥离；
    - html 实体还原（&beta; → β、&amp; → &）；
    - 合并多余空白与空行。
    """
    if not raw:
        return ""
    text = raw.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    text = text.replace("</p>", "\n").replace("<p>", "\n")
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    lines = []
    for line in text.split("\n"):
        line = _SPACE_RE.sub(" ", line).strip()
        if line:
            lines.append(line)
    text = "\n".join(lines)
    return _BLANK_LINE_RE.sub("\n\n", text).strip()


def split_trade_names(raw: str | None) -> list[str]:
    """商品名段为顿号/逗号分隔的别名串，拆为独立别名。"""
    if not raw:
        return []
    parts = re.split(r"[、,，/；;]", raw)
    return [p.strip() for p in parts if p.strip()]


def section_code_of(type_value) -> str | None:
    if type_value is None:
        return None
    return SECTION_CATALOG.get(int(type_value), (None,))[0]


# 可回答患者咨询的实质段落；只有名称/分类的"类目骨架"实体不含任何这些段
ANSWERABLE_SECTIONS = (
    "intro", "indications", "dosage", "adverse", "contraindication",
    "caution", "interaction", "ingredients", "pharmacology",
)


def has_answerable_content(profile: dict) -> bool:
    """判断药品档案是否有可用于咨询回答的实质正文（区别于类目骨架节点）。"""
    sections = profile.get("sections", {})
    return any(sections.get(code) for code in ANSWERABLE_SECTIONS)


def build_semantic_text(profile: dict, *, max_len: int = 2200) -> str:
    """把一个药品实体拼装为「一药一文本」的语义检索文档。

    用于疾病→用药的语义召回：覆盖名称/别名/分类/简介/适应病症/用法要点，
    不含鉴别、检查、含量测定等药学检验段。
    """
    sections = profile.get("sections", {})

    def take(code: str, limit: int) -> str:
        return (sections.get(code) or "")[:limit]

    parts = [f"药品名称：{profile.get('medicine', '')}"]
    aliases = profile.get("trade_names") or take("trade_names", 200)
    if aliases:
        parts.append(f"商品名/别名：{aliases}")
    category = take("category_path", 160) or take("drug_type", 160)
    if category:
        parts.append(f"药品分类：{category}")
    form_route = "；".join(
        x for x in (take("dosage_form", 40), take("route", 40)) if x
    )
    if form_route:
        parts.append(f"剂型给药：{form_route}")
    intro = take("intro", 500)
    if intro:
        parts.append(f"简介：{intro}")
    indications = take("indications", 900)
    if indications:
        parts.append(f"适应病症：{indications}")
    dosage = take("dosage", 350)
    if dosage:
        parts.append(f"用法用量：{dosage}")
    return "\n".join(parts)[:max_len]

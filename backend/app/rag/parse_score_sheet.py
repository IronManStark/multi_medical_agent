import re
from dataclasses import dataclass, field

import openpyxl

XLSX_PATH = (
    "/Users/chendebin/Desktop/QM0.1浙大二院/"
    "浙江省住院病历质量检查评分表（2021版）-修正版-cw_副本.xlsx"
)

DATA_START_ROW = 4
DATA_END_ROW = 144

CHAPTER_RANGES = [
    (4, 11, "病案首页"),
    (12, 42, "入院记录"),
    (43, 49, "首次病程录"),
    (50, 93, "病程记录"),
    (94, 111, "围手术期相关记录"),
    (112, 117, "出院（死亡）记录"),
    (118, 126, "知情同意书"),
    (127, 131, "会诊记录"),
    (132, 134, "医嘱单"),
    (135, 144, "书写基本要求"),
]

CHAPTER_DIMENSION = {
    "病案首页": "completeness",
    "入院记录": "completeness",
    "首次病程录": "timeliness",
    "病程记录": "clinical_logic",
    "围手术期相关记录": "surgery",
    "出院（死亡）记录": "timeliness",
    "知情同意书": "consent",
    "会诊记录": "consultation",
    "医嘱单": "format",
    "书写基本要求": "format",
}


@dataclass
class ScoreRule:
    row: int
    chapter: str
    item_name: str
    item_score: float | None
    requirement: str | None
    detail: str
    deduction: float
    veto: bool
    dimension: str
    rule_code: str = ""

    @property
    def severity(self) -> str:
        if self.veto:
            return "A"
        return "B" if self.deduction >= 2 else "C"


def chapter_of(row: int) -> str:
    for start, end, name in CHAPTER_RANGES:
        if start <= row <= end:
            return name
    return "其他"


def parse_deduction(text: str) -> tuple[float, bool]:
    veto = "单项否决" in text
    if veto:
        return 10.0, True
    nums = [float(x) for x in re.findall(r"(\d+(?:\.\d)?)\s*分", text)]
    if nums:
        return max(nums), False
    return 0.0, False


def load_rules() -> list[ScoreRule]:
    wb = openpyxl.load_workbook(XLSX_PATH, data_only=True)
    ws = wb["Sheet1"]

    b_value_of: dict[int, object] = {}
    for row in range(DATA_START_ROW, DATA_END_ROW + 1):
        b_value_of[row] = ws.cell(row=row, column=2).value
    for mr in ws.merged_cells.ranges:
        if mr.min_col == 2 and mr.max_col == 2:
            top_val = ws.cell(row=mr.min_row, column=2).value
            for row in range(mr.min_row, mr.max_row + 1):
                b_value_of[row] = top_val

    item_meta: dict[str, tuple[float | None, str | None]] = {}

    rules: list[ScoreRule] = []
    for row in range(DATA_START_ROW, DATA_END_ROW + 1):
        item = b_value_of.get(row)
        item_name = re.sub(r"\s+", "", str(item)) if item else None
        if not item_name:
            continue

        c_val = ws.cell(row=row, column=3).value
        d_val = ws.cell(row=row, column=4).value
        if item_name not in item_meta and (c_val is not None or d_val is not None):
            try:
                score = float(c_val) if c_val is not None else None
            except (TypeError, ValueError):
                score = None
            item_meta[item_name] = (score, str(d_val).strip() if d_val else None)

        e_val = ws.cell(row=row, column=5).value
        if e_val is None:
            continue
        detail = re.sub(r"[ \t]+", " ", str(e_val)).strip()
        detail_clean = re.sub(r"^\d+[.、]\s*", "", detail)
        if len(detail_clean) < 4:
            continue

        deduction, veto = parse_deduction(detail_clean)
        chapter = chapter_of(row)
        rule = ScoreRule(
            row=row,
            chapter=chapter,
            item_name=item_name,
            item_score=item_meta.get(item_name, (None, None))[0],
            requirement=item_meta.get(item_name, (None, None))[1],
            detail=detail_clean,
            deduction=deduction,
            veto=veto,
            dimension=CHAPTER_DIMENSION.get(chapter, "format"),
        )
        rules.append(rule)

    chapter_order = {name: i + 1 for i, (_, _, name) in enumerate(CHAPTER_RANGES)}
    for r in rules:
        r.rule_code = f"ZJ2021-{chapter_order[r.chapter]:02d}-R{r.row}"
    return rules


if __name__ == "__main__":
    rules = load_rules()
    print(f"共解析评分细则 {len(rules)} 条")
    veto_rules = [r for r in rules if r.veto]
    print(f"单项否决 {len(veto_rules)} 条")
    from collections import Counter
    chap_counter = Counter(r.chapter for r in rules)
    for _, _, name in CHAPTER_RANGES:
        print(f"  {name}: {chap_counter.get(name, 0)} 条")
    print("\n否决项预览:")
    for r in veto_rules:
        print(f"  {r.rule_code} [{r.chapter}/{r.item_name}] {r.detail[:50]}")

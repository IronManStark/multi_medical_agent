"""《浙江省住院病历质量检查评分表（2021版）》Excel 解析器。

表结构（Sheet1，150 行，B/C/D/E 四列有效）：
- B 列：评分项目（跨行合并，如"现病史"占 R16-20）；病案首页占 R4-11
- C 列：该项目分值
- D 列：检查要求
- E 列：评分说明，每个序号一行（含"单项否决"或"扣 X 分"）
解析产出：章节 → 项目 → 评分细则列表（含扣分/否决标记）。

官方口径（R147-149 备注）：
- 总分 100；单项否决扣 10 分不累积；重复项目不重复扣分；
- 90 分以下为乙级，80 分以下为丙级。
"""
import re
from dataclasses import dataclass, field

import openpyxl

XLSX_PATH = (
    "/Users/chendebin/Desktop/QM0.1浙大二院/"
    "浙江省住院病历质量检查评分表（2021版）-修正版-cw_副本.xlsx"
)

DATA_START_ROW = 4
DATA_END_ROW = 144

# 行号区间 → 大章节（依据 A 列合并与表结构人工核对）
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

# 章节 → 质检维度归类（与 check_dimension 对齐）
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
    item_score: float | None       # 该项目分值
    requirement: str | None        # 检查要求 D 列
    detail: str                    # 评分说明 E 列原文
    deduction: float               # 解析扣分（范围取上限）
    veto: bool                     # 是否单项否决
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
    """从评分说明解析扣分值（范围取上限）与否决标记。"""
    veto = "单项否决" in text
    if veto:
        return 10.0, True
    # 匹配 "酌扣 2～5 分" / "扣 1-3 分" / "扣 0.5 分/处" 等，取最大数字
    nums = [float(x) for x in re.findall(r"(\d+(?:\.\d)?)\s*分", text)]
    if nums:
        return max(nums), False
    return 0.0, False


def load_rules() -> list[ScoreRule]:
    wb = openpyxl.load_workbook(XLSX_PATH, data_only=True)
    ws = wb["Sheet1"]

    # 建立 B 列合并映射：任意行 → 所属合并区首行的值
    b_value_of: dict[int, object] = {}
    for row in range(DATA_START_ROW, DATA_END_ROW + 1):
        b_value_of[row] = ws.cell(row=row, column=2).value
    for mr in ws.merged_cells.ranges:
        if mr.min_col == 2 and mr.max_col == 2:
            top_val = ws.cell(row=mr.min_row, column=2).value
            for row in range(mr.min_row, mr.max_row + 1):
                b_value_of[row] = top_val

    # 每个项目的首行记录 C/D（分值、检查要求）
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
        # 去掉行首序号 "1. " "10. "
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

    # 生成 rule_code：ZJ2021-{章节序号}-{行号}，稳定且可溯源
    chapter_order = {name: i + 1 for i, (_, _, name) in enumerate(CHAPTER_RANGES)}
    for r in rules:
        r.rule_code = f"ZJ2021-{chapter_order[r.chapter]:02d}-R{r.row}"
    return rules


if __name__ == "__main__":
    rules = load_rules()
    print(f"共解析评分细则 {len(rules)} 条")
    veto_rules = [r for r in rules if r.veto]
    print(f"单项否决 {len(veto_rules)} 条")
    # 按章节统计
    from collections import Counter
    chap_counter = Counter(r.chapter for r in rules)
    for _, _, name in CHAPTER_RANGES:
        print(f"  {name}: {chap_counter.get(name, 0)} 条")
    print("\n否决项预览:")
    for r in veto_rules:
        print(f"  {r.rule_code} [{r.chapter}/{r.item_name}] {r.detail[:50]}")

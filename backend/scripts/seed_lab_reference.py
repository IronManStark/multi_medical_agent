"""检验指标参考范围种子数据（幂等 upsert，可重复执行）。

仅覆盖体检高频指标（成人常用口径），正式使用前应由检验科按本院试剂/设备
口径核对补充。维护方式见 docs/12 第 6 节与物理报告设计说明。

用法：backend/.venv/bin/python scripts/seed_lab_reference.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.infra.mysql import SessionFactory, engine  # noqa: E402
from app.models import Base  # noqa: E402
from app.models.physical_report import LabReference  # noqa: E402

# (code, name, aliases, category, unit, sex, low, high, ref_text, note, sort)
ITEMS = [
    # ---------------- 血常规 ----------------
    ("WBC", "白细胞计数", "白细胞、WBC、LEU", "血常规", "10^9/L", "ALL", 3.5, 9.5, None,
     "升高多见于细菌感染、应激；降低可见于病毒感染、药物或骨髓抑制。", 10),
    ("RBC-M", "红细胞计数", "红细胞、RBC", "血常规", "10^12/L", "M", 4.3, 5.8, None,
     "反映携氧能力，降低提示贫血，升高可见于脱水或红细胞增多症。", 20),
    ("RBC-F", "红细胞计数", "红细胞、RBC", "血常规", "10^12/L", "F", 3.8, 5.1, None,
     "反映携氧能力，降低提示贫血，升高可见于脱水或红细胞增多症。", 21),
    ("HGB-M", "血红蛋白", "血色素、HGB、Hb", "血常规", "g/L", "M", 130, 175, None,
     "降低是贫血的主要依据；建议结合红细胞压积与铁代谢指标综合看。", 30),
    ("HGB-F", "血红蛋白", "血色素、HGB、Hb", "血常规", "g/L", "F", 115, 150, None,
     "降低是贫血的主要依据；建议结合红细胞压积与铁代谢指标综合看。", 31),
    ("PLT", "血小板计数", "血小板、PLT", "血常规", "10^9/L", "ALL", 125, 350, None,
     "降低增加出血风险，升高可见于感染/缺铁/骨髓增殖性疾病。", 40),
    ("NEUT-PCT", "中性粒细胞百分比", "中性粒细胞比例、NEUT%", "血常规", "%", "ALL", 40, 75, None,
     "比例升高常提示细菌感染；明显异常需结合绝对值。", 50),
    ("LYMPH-PCT", "淋巴细胞百分比", "淋巴细胞比例、LYMPH%", "血常规", "%", "ALL", 20, 50, None,
     "升高常见于病毒感染；持续明显异常建议就医复查。", 60),
    ("MONO-PCT", "单核细胞百分比", "单核细胞比例、MONO%", "血常规", "%", "ALL", 3, 10, None,
     "轻度升高可见于感染恢复期，明显升高需进一步检查。", 70),
    ("HCT", "红细胞压积", "红细胞比容、HCT", "血常规", "%", "ALL", 35, 50, None,
     "与血红蛋白一起用于判断贫血和血液浓缩。", 80),
    ("MCV", "平均红细胞体积", "MCV、红细胞平均体积", "血常规", "fL", "ALL", 82, 100, None,
     "用于贫血形态分类：大细胞/正细胞/小细胞性贫血。", 90),
    ("MCH", "平均红细胞血红蛋白量", "MCH", "血常规", "pg", "ALL", 27, 34, None,
     "联合 MCV/MCHC 用于贫血类型判断。", 100),
    ("MCHC", "平均红细胞血红蛋白浓度", "MCHC", "血常规", "g/L", "ALL", 316, 354, None,
     "降低可见于缺铁性贫血等。", 110),
    # ---------------- 肝功能 ----------------
    ("ALT", "丙氨酸氨基转移酶", "谷丙转氨酶、ALT、GPT", "肝功能", "U/L", "ALL", 9, 50, None,
     "肝细胞损伤敏感指标，升高常见于脂肪肝、肝炎、饮酒、药物影响。", 120),
    ("AST", "天门冬氨酸氨基转移酶", "谷草转氨酶、AST、GOT", "肝功能", "U/L", "ALL", 15, 40, None,
     "升高可见于肝损伤、心肌或肌肉损伤，需结合 ALT 与其他指标。", 130),
    ("TBIL", "总胆红素", "总胆、TBIL、TB", "肝功能", "μmol/L", "ALL", 3.4, 20.5, None,
     "升高提示黄疸/胆红素代谢异常，需区分直接/间接胆红素。", 140),
    ("DBIL", "直接胆红素", "结合胆红素、DBIL", "肝功能", "μmol/L", "ALL", 0, 6.8, None,
     "明显升高需警惕胆道梗阻、肝细胞性黄疸。", 150),
    ("ALB", "白蛋白", "ALB、清蛋白", "肝功能", "g/L", "ALL", 40, 55, None,
     "反映营养与肝脏合成功能，降低可见于营养不良、肾病、肝病。", 160),
    ("GGT", "γ-谷氨酰转肽酶", "谷氨酰转肽酶、GGT、γ-GT", "肝功能", "U/L", "ALL", 10, 60, None,
     "升高常见于饮酒、脂肪肝、胆道疾病，对酒精性肝损较敏感。", 170),
    ("ALP", "碱性磷酸酶", "ALP、AKP", "肝功能", "U/L", "ALL", 45, 125, None,
     "升高可见于胆道疾病、骨代谢活跃，需结合 GGT/胆红素判断来源。", 180),
    # ---------------- 肾功能/代谢 ----------------
    ("CR-M", "肌酐", "血肌酐、Cr、CREA", "肾功能", "μmol/L", "M", 57, 97, None,
     "反映肾小球滤过功能，升高提示肾功能受损，也受体格/肌肉量影响。", 190),
    ("CR-F", "肌酐", "血肌酐、Cr、CREA", "肾功能", "μmol/L", "F", 41, 73, None,
     "反映肾小球滤过功能，升高提示肾功能受损，也受体格/肌肉量影响。", 191),
    ("BUN", "尿素氮", "尿素、BUN、UREA", "肾功能", "mmol/L", "ALL", 3.1, 8.0, None,
     "升高可见于肾功能下降、高蛋白饮食或脱水。", 200),
    ("UA-M", "尿酸", "UA、URIC", "肾功能", "μmol/L", "M", 208, 428, None,
     "长期升高增加痛风、肾结石风险，建议低嘌呤饮食、限酒、多饮水。", 210),
    ("UA-F", "尿酸", "UA、URIC", "肾功能", "μmol/L", "F", 155, 357, None,
     "长期升高增加痛风、肾结石风险，建议低嘌呤饮食、限酒、多饮水。", 211),
    ("GLU", "空腹血糖", "血糖、GLU、FBG", "血糖", "mmol/L", "ALL", 3.9, 6.1, None,
     "6.1-7.0 为空腹血糖受损，≥7.0 需复查并排查糖尿病（需重复确认）。", 220),
    ("HBA1C", "糖化血红蛋白", "HbA1c、糖化", "血糖", "%", "ALL", 4.0, 6.0, None,
     "反映近 2~3 个月平均血糖，≥6.5% 需警惕糖尿病（建议内分泌科复查）。", 230),
    # ---------------- 血脂 ----------------
    ("TC", "总胆固醇", "胆固醇、TC、CHOL", "血脂", "mmol/L", "ALL", None, 5.2, None,
     "升高增加动脉粥样硬化与心脑血管病风险，建议低脂饮食与运动。", 240),
    ("TG", "甘油三酯", "TG、三酰甘油", "血脂", "mmol/L", "ALL", 0.56, 1.7, None,
     "升高与饮食、饮酒、代谢综合征相关，重度升高有胰腺炎风险。", 250),
    ("LDL", "低密度脂蛋白胆固醇", "低密度脂蛋白、LDL-C、LDL", "血脂", "mmol/L", "ALL", None, 3.4, None,
     "‘坏胆固醇’，越低越好（心脑血管高危人群目标更严格，需医生个体化设定）。", 260),
    ("HDL", "高密度脂蛋白胆固醇", "高密度脂蛋白、HDL-C、HDL", "血脂", "mmol/L", "ALL", 1.04, 1.55, None,
     "‘好胆固醇’，偏低不利于血管保护，运动有助于提升。", 270),
    # ---------------- 尿常规（定性） ----------------
    ("URINE-PRO", "尿蛋白", "PRO、尿蛋白质", "尿常规", None, "ALL", None, None, "阴性",
     "持续阳性需排查肾炎、高血压肾损等，建议晨尿复查/肾内科就诊。", 280),
    ("URINE-GLU", "尿糖", "GLU、尿葡萄糖", "尿常规", None, "ALL", None, None, "阴性",
     "阳性提示血糖可能超过肾糖阈，建议查空腹血糖与糖化血红蛋白。", 290),
    ("URINE-BLD", "尿潜血", "BLD、尿隐血", "尿常规", None, "ALL", None, None, "阴性",
     "阳性可见于结石、感染、肾炎等，女性需避开经期后复查。", 300),
    ("URINE-LEU", "尿白细胞", "LEU、尿WBC、尿白细胞酯酶", "尿常规", None, "ALL", None, None, "阴性",
     "阳性常提示泌尿系感染，可结合尿频尿急尿痛症状就诊。", 310),
    ("URINE-KET", "尿酮体", "KET、酮体", "尿常规", None, "ALL", None, None, "阴性",
     "阳性可见于饥饿/低碳饮食，糖尿病患者阳性需警惕酮症酸中毒。", 320),
    # ---------------- 甲状腺/肿瘤标志物/其他 ----------------
    ("TSH", "促甲状腺激素", "TSH、促甲状腺素", "甲状腺", "mIU/L", "ALL", 0.27, 4.2, None,
     "升高常见于甲减，降低常见于甲亢，需结合 FT3/FT4 判读。", 330),
    ("AFP", "甲胎蛋白", "AFP、胎甲球", "肿瘤标志物", "ng/mL", "ALL", None, 7.0, None,
     "升高需结合肝脏超声等复查，轻度升高也可见于良性肝病，不等于确诊肿瘤。", 340),
    ("CEA", "癌胚抗原", "CEA", "肿瘤标志物", "ng/mL", "ALL", None, 5.0, None,
     "轻度升高可见于吸烟/炎症，持续升高或进行性上升需进一步检查。", 350),
    ("CRP", "C反应蛋白", "CRP、C-反应蛋白", "炎症指标", "mg/L", "ALL", None, 10.0, None,
     "急性炎症/感染/组织损伤时升高，需结合血常规与临床表现。", 360),
]


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionFactory() as session:
        for code, name, aliases, category, unit, sex, low, high, ref_text, note, sort_no in ITEMS:
            row = (
                await session.execute(
                    select(LabReference).where(LabReference.item_code == code)
                )
            ).scalars().first()
            values = dict(
                name=name, aliases=aliases, category=category, unit=unit, sex_scope=sex,
                age_min=None, age_max=None, ref_low=low, ref_high=high,
                ref_text=ref_text, clinical_note=note, sort_no=sort_no, active=True,
            )
            if row is None:
                session.add(LabReference(item_code=code, **values))
            else:
                for k, v in values.items():
                    setattr(row, k, v)
        await session.commit()
    print(f"[OK] 参考范围种子完成：{len(ITEMS)} 条指标（含性别分行）")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

"""质控规范知识库的领域模型（版本化 / 可维护 / 可扩展）。

规范来源（第一步先固化枚举，后续入库维护）：
1. 《病历书写基本规范》
2. 浙江省住院病历质量检查评分表
3. 国家电子病历相关管理规范
4. 医院内部病历质控规则

每条规则带：来源、版本号、生效状态、适用章节，支持灰度与回溯。
"""
from dataclasses import dataclass
from enum import Enum


class RegulationSource(str, Enum):
    WRITING_BASIC = "writing_basic"          # 病历书写基本规范
    ZHEJIANG_SCORE = "zhejiang_score"        # 浙江省住院病历质量检查评分表
    NATIONAL_EMR = "national_emr"            # 国家电子病历管理规范
    HOSPITAL_INTERNAL = "hospital_internal"  # 医院内部质控规则


SOURCE_LABELS = {
    RegulationSource.WRITING_BASIC: "《病历书写基本规范》",
    RegulationSource.ZHEJIANG_SCORE: "浙江省住院病历质量检查评分表",
    RegulationSource.NATIONAL_EMR: "国家电子病历管理规范",
    RegulationSource.HOSPITAL_INTERNAL: "医院内部病历质控规则",
}


@dataclass
class RegulationEntry:
    rule_id: str
    source: RegulationSource
    version: str
    title: str
    content: str
    chapter: str | None = None
    score_weight: float | None = None  # 评分表扣分权重
    active: bool = True

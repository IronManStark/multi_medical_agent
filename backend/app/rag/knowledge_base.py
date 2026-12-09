from dataclasses import dataclass
from enum import Enum


class RegulationSource(str, Enum):
    WRITING_BASIC = "writing_basic"
    ZHEJIANG_SCORE = "zhejiang_score"
    NATIONAL_EMR = "national_emr"
    HOSPITAL_INTERNAL = "hospital_internal"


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
    score_weight: float | None = None
    active: bool = True

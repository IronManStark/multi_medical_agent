# 12. 智能问诊 Agent 概要设计与诊疗知识库维护方案

## 12.1 场景定位与合规边界

面向**门诊诊前**的智能问诊（AI 预问诊 / AI 分诊导诊），覆盖主流互联网医院与门诊自助机问诊场景：

1. **急症识别与安全拦截**：胸痛、卒中、呼吸困难、大出血、意识障碍等红旗症状确定性识别，立即给急诊/120 建议；
2. **结构化病史采集**：主诉、现病史（起病/部位/性质/持续/程度/诱因/加重缓解）、伴随与阴性鉴别症状、既往史/用药/过敏/孕哺；
3. **多轮缺口追问**：按主诉匹配问诊模板，每轮只问 1~2 个关键缺口，最多 3 轮，避免一次性抛长问卷；
4. **鉴别方向评估**：结合疾病知识库给出"可能方向 + 依据 + 不支持点"，只用程度词（较可能/需排除），**禁止确诊表述**；
5. **预检分诊**：推荐就诊科室、紧急度分级、建议检查方向、非药物处理、明确就医时机。

**边界**：不开具处方、不调整处方药剂量、不替代医生诊断；信息不足或超出诊前范围时引导线下就医。

## 12.2 子图结构（LangGraph）

```
START
 ├─ emergency_gate     急症安全闸
 │    ├─ 命中红旗 → emergency_advice（确定性模板，禁止 LLM 改写安全结论）→ END
 │    └─ 未命中 ↓
 ├─ intake_struct      主诉/病史结构化：LLM 从本轮输入抽取补丁，与 Redis 中的问诊档案合并
 ├─ gap_interview      问诊缺口分析（模板必填字段 vs 已采集）
 │    ├─ 有缺口且追问 <3 轮 → ask_followup（生成追问话术）→ END
 │    └─ 信息充分 ↓
 ├─ retrieve_knowledge RAG：疾病语义召回 + 指南/科普召回
 ├─ assess             鉴别评估：LLM 结构化 JSON（疾病候选/依据/检查方向…）
 ├─ triage_plan        分诊：确定性"症状→科室"路由 + 紧急度 + 建议排版（Python 统一渲染）
 └─ persist            问诊档案与阶段写回 Redis                        → END
```

每个用户轮次调用一次图；多轮状态靠 Redis 工作态延续（与病历质检同一套 `load/save_working_state`）。

### done 事件结构化字段

| 字段 | 说明 |
|---|---|
| `consult_stage` | `emergency` / `followup` / `assessment` |
| `urgency` | `emergency`立即急诊 / `urgent`24h 内尽快 / `outpatient`建议门诊 / `observe`居家观察 |
| `red_flags` | 命中的红旗规则 `[{code,label,advice}]` |
| `departments` | 分诊科室 `[{code,name,reason}]` |
| `differential` | 鉴别方向 `[{disease,dept,likelihood,basis}]]` |
| `profile_summary` | 已采集病史摘要（前端展示采集进度） |
| `follow_up_question` | 追问阶段的问题 |

## 12.3 诊疗知识库设计（MySQL：平台运营库 medical_agent）

| 表 | 用途 | 维护方 |
|---|---|---|
| `clin_department` | 科室字典（编码/名称/上级/别名/排序） | 院内挂号科室映射，一次性维护 |
| `clin_red_flag` | 红旗急症规则（关键词组、分级、处置建议） | 医务/运营按急症清单维护 |
| `clin_symptom_route` | 症状→科室确定性路由（关键词/别名/科室/优先级） | 分诊台经验规则维护 |
| `clin_interview_template` | 问诊模板（适用主诉、追问字段、话术、是否必填、排序） | 按科室模板维护 |
| `clin_disease` | 疾病知识（名称/科室/简介/症状/红旗/检查方向/向量化标记） | 少而精，持续补充 |

### 红旗规则口径（确定性闸门）

- 规则按"**组内 AND、组间 OR**"匹配：`keyword_groups` 例：`"胸痛 AND 大汗|持续 AND 胸痛 AND 压榨样"`，命中任一短语组即触发；
- `level=A` 为立即急诊级（直接短路），`level=B` 为高危警示级（评估页强提醒 + 建议尽快就医）；
- 安全建议来自数据库 `advice` 字段原文，LLM 不得改写，仅允许在其后补充非药物常识。

## 12.4 RAG 向量库（Milvus，两个独立集合）

| 集合 | 粒度 | 主键 | 来源 | 同步方式 |
|---|---|---|---|---|
| `clin_disease_kb` | 一疾病一向量 | `disease_code` | MySQL `clin_disease` | `scripts/sync_clinical_disease.py` 幂等 upsert |
| `clin_guideline_kb` | 指南/科普文档块 | `chunk_id`(内容 hash) | `docs/clinical_guidelines/*.md` | `scripts/ingest_clinical_guidelines.py` 切块导入 |

- 嵌入模型统一 BAAI/bge-small-zh-v1.5（512 维，COSINE），与其余集合物理隔离；
- 疾病语义文本 = 名称 + 别名 + 所属科室 + 典型症状 + 简介 + 检查方向；
- 指南切块按二级标题分段（约 500~900 字/块，保留来源/章节元数据），用于评估节点补充权威依据；
- 两个集合不可用时安全降级为空召回，不阻断问诊。

## 12.5 代码开发提示词任务（落地顺序）

1. **数据层**：新建 5 张 clin_* ORM 表并注册 metadata；`init_mysql.py` 建表；种子脚本覆盖发热/咳嗽/头痛/胸痛/腹痛/腹泻/咽痛/皮疹 8 个主诉的红旗、路由、模板与 8~10 个疾病样例。
2. **规则引擎**：红旗规则"组内 AND/组间 OR"匹配器；症状→科室路由器；模板缺口计算器；均带内存缓存。
3. **RAG 层**：两个 Milvus 集合封装（建集合/upsert/检索/计数/删除）+ 疾病同步服务（参照 medicine_kb 的进度状态模式）+ 指南切块导入脚本。
4. **Agent 层**：consultation 子包（state/prompts/nodes/agent），实现安全闸→结构化→缺口追问→RAG→鉴别→分诊全链路；LLM 输出 JSON 并做解析兜底；安全结论确定性化。
5. **接线**：注册 smart_consultation 启用；orchestrator/SSE 透传 consult_* 字段；`/consult-kb/status`、`/consult-kb/sync` 接口；健康检查接入。
6. **前端**：Agent 启用（去灰）、问诊专属问候语/占位符；气泡下新增急症告警条、采集进度、科室/紧急度标签、鉴别方向卡片；健康页新增疾病/指南向量库状态与同步按钮。
7. **验证**：急症拦截（胸痛压榨样→急诊短路）、多轮追问（发热→问体温/病程…）、信息充分后评估（急性胃肠炎方向+消化内科）、跨轮承接。

## 12.6 基础数据与 RAG 知识库后续维护方案（本次只搭骨架+种子）

- **科室/红旗/路由/模板**：直接维护 MySQL（本次种子脚本可重复执行做幂等 upsert）；后续在「知识库管理台」增删改，规则改动即时生效（内存缓存 60s 或提供刷新接口）；
- **疾病知识**：往 `clin_disease` 插入/修订行后，执行 `python scripts/sync_clinical_disease.py`（或点健康页按钮）即幂等重建疾病向量；
- **诊疗指南/科普**：把 Markdown/文本放入 `docs/clinical_guidelines/`（文件名建议 `来源_标题_版本.md`，文内用 `#`/`##` 标题分节），执行 `python scripts/ingest_clinical_guidelines.py` 自动切块、按内容 hash 去重导入；
- **质量要求**：红旗规则与科室路由需由医务/分诊岗复核后上线；疾病与指南内容标注来源与版本；向量库仅用于"找相关知识"，回答仍需 LLM 基于召回原文组织，召回为空时不得编造。

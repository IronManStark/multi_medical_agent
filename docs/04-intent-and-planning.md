# 04 · 意图识别与 Planning 设计

## 1. 意图识别（Intent Recognition）

代码锚点：`app/agents/record_qc/nodes.py::understand_intent_node`
提示词：`app/agents/record_qc/prompts.py::INTENT_HINT`

### 1.1 三分类体系

| intent | 触发场景 | 下游差异 |
|---|---|---|
| rule_query | 规范条文查询（"抢救几小时补记""扣分标准"） | RAG 问答，不加载住院 bundle |
| quality_check | 发起住院级质检 / 提供住院号 / 要求检查病历 | 完整链路：聚合+计划+报告+落库 |
| general | 其他寒暄、泛化问题 | 普通问答 |

### 1.2 LLM 优先 + 关键词降级

```mermaid
flowchart LR
    A[用户输入] --> B{LLM 可用?}
    B -->|是| C[LLM 分类<br/>输出类别英文标识]
    C --> D{可解析为<br/>三类之一?}
    D -->|是| E[采用 LLM 结果]
    D -->|否| F[关键词规则兜底]
    B -->|否/异常| F
    F --> G[规范词→rule_query<br/>质检词→quality_check<br/>其余→general]
```

- LLM 路径：`temperature=0`，系统提示要求"只输出类别英文标识"，并对返回做子串归一（容忍模型输出多余文字）；
- 降级关键词：
  - rule_query：规范 / 规定 / 条款 / 评分 / 扣分
  - quality_check：质检 / 质控 / 病历 / 住院 / 检查一下 / 查房 / 病程
  - 其余 → general
- 任何模型异常都不影响主流程，记 warning 后走规则。

### 1.3 与平台路由的分层

- **平台路由**（orchestrator）：决定"哪个 Agent"（多 Agent 时代在 4 个 Agent 间选）；
- **Agent 内意图**（本节点）：决定"这个 Agent 用哪条任务路径"。
两者是不同层级，避免把 Agent 选择和任务类型混在一次分类里。

## 2. Planning（质检计划动态生成）

代码锚点：`app/agents/record_qc/planner.py::plan_node`

### 2.1 为什么要计划节点

不同病例风险点完全不同：输血患者要查血型一致性与输血同意书，手术患者要查手术记录与麻醉同意，死亡病例要查死亡讨论。固定 checklist 既浪费 token 又抓不住重点。计划节点**在读完住院 bundle 之后、生成报告之前**，按病例特征动态决定语义检查维度。

### 2.2 计划产出结构

```json
{
  "planner": "llm",
  "dimensions": [
    {"key": "consent", "name": "输血安全与知情同意", "focus": "同意书签署、血型一致性、输血成分与执行是否相符"},
    {"key": "clinical_logic", "name": "会诊质量与时效", "focus": "会诊申请/执行/意见落实是否闭环"}
  ],
  "case_flags": ["transfusion", "consultation"],
  "notes": "本病例有输血+多次会诊，重点检查知情同意与诊疗闭环"
}
```

### 2.3 计划生成依据

输入给计划模型的是 bundle 的**特征摘要**（不是全部正文，节省 token）：

| 特征 | 来源字段 |
|---|---|
| 科室 | visit.department |
| 是否手术 | visit.surgical_patient |
| 病历标签 | visit.tags（HIS json：1死亡/2输血/3危重/5抢救/7手术…） |
| 文书类别构成 | bundle.category_summary（有无输血记录/抢救/会诊/手术文书） |
| 预检问题数 | bundle.deadline_findings 长度 |

### 2.4 降级策略

- LLM 不可用 / 返回非法 JSON / dimensions 为空 → 使用 5 个内置默认维度：
  前后一致性、知情同意、内容完整性、拷贝复制、诊疗逻辑闭环（`DEFAULT_DIMENSIONS`）；
- 同时用确定性规则 `_derive_flags` 从文书类别与标签推导 case_flags（transfusion/surgery/rescue/consultation）；
- `planner` 字段标注 `"llm"` 或 `"fallback"`，可追溯计划来源。

### 2.5 JSON 健壮解析

`_safe_json` 处理三种常见模型输出：纯 JSON、带 ```json 围栏、JSON 嵌在解释文字中（截取首个 `{` 到末个 `}`），全部失败才降级。

## 3. 意图与计划如何影响最终生成

- `intent != quality_check` 或无 bundle：跳过计划（plan=None）、跳过报告落库（persist 节点条件短路）；
- `intent == quality_check`：计划被注入生成提示词的【本次质检计划】段，并作为结构化抽取时的维度依据；
- 计划随报告持久化到 `qc_report.plan_json`，报告详情页可回看"当时按哪些维度查的"。

## 4. 设计要点小结

1. **分类与规划分离**：意图节点只判任务类型，计划节点只做检查维度规划，职责单一；
2. **计划基于证据**：用真实标签/文书构成驱动，而非让模型凭空想象风险；
3. **永远有兜底**：LLM 任何环节失败都有确定性默认行为，保证可用性；
4. **计划可审计**：落库保存，质检结论可回溯到"当时的检查计划"。

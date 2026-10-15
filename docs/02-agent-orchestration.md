# 02 · Agent 编排设计

## 1. 两层编排结构

平台采用「平台编排器 + 专业 Agent 子图」两层结构，为未来 4 个 Agent 扩展预留位置。

```mermaid
flowchart LR
    REQ[用户请求] --> ORC[平台编排器<br/>PlatformOrchestrator]
    ORC --> MEM[注入短期记忆<br/>写 Redis 工作态]
    ORC --> ROUTE{Agent 路由}
    ROUTE -->|record_qc| A1[病历文书质检 Agent ✅]
    ROUTE -.->|预留| A2[智能问诊 Agent]
    ROUTE -.->|预留| A3[用药咨询 Agent]
    ROUTE -.->|预留| A4[体检报告解读 Agent]
    A1 --> G1[质检 LangGraph 编译子图]
```

代码锚点：
- 编排器：`app/agents/orchestrator.py`（`PlatformOrchestrator.run`）
- 注册表：`app/agents/registry.py`（`AgentRegistry`，单例 `AGENT_REGISTRY`）
- Agent 基类：`app/agents/base.py`（`BaseAgent` + `AgentDescriptor`）
- 注册动作：`app/agents/__init__.py`

## 2. Agent 注册表

注册表在应用启动时（`import app.agents`）实例化每个 Agent 并登记：

| agent_id | 名称 | 状态 | 描述 |
|---|---|---|---|
| record_qc | 病历文书质检 Agent | enabled | 住院级病历质量检查与评分 |
| smart_consultation | 智能问诊 Agent | disabled（置灰"即将上线"） | — |
| medication_advisor | 用药咨询 Agent | disabled | — |
| physical_report | 体检报告解读 Agent | disabled | — |

路由规则（`route_agent_id`）：
1. 请求显式带 `agent_id` 且已注册 → 直接使用；
2. 否则 → `default_agent()`（当前为 record_qc）；
3. 未来：用 LLM 基于各 Agent 的 name/description 做意图分类（代码中已留 TODO 与注入点）。

## 3. 质检 Agent 的 LangGraph 状态图

代码锚点：`app/agents/record_qc/agent.py::build_record_qc_graph`

```mermaid
flowchart TD
    S([START]) --> N1[understand_intent<br/>意图识别]
    N1 --> N2[react_tools<br/>ReAct 工具调用]
    N2 --> N3[retrieve_regulations<br/>RAG 规范向量检索]
    N3 --> N4[aggregate_context<br/>住院上下文聚合]
    N4 --> N5[make_plan<br/>Planning 质检计划]
    N5 --> N6[generate_answer<br/>结论生成]
    N6 --> N7[persist_report<br/>报告评分落库]
    N7 --> E([END])
```

> 设计说明：当前为**线性主图 + 图内 ReAct 子循环**结构。节点之间通过共享状态（`QcGraphState`）传递数据，不直接相互调用，保证每个节点可独立测试、可替换。ReAct 的多步循环封装在 `react_tools` 节点内部（见 [03 文档](./03-react-and-function-calling.md)），不把工具循环暴露到主图层，降低图复杂度。

### 各节点输入输出

| 节点 | 代码 | 关键输入 | 关键输出 |
|---|---|---|---|
| understand_intent | `nodes.py` | user_input, model_name | intent ∈ rule_query/quality_check/general |
| react_tools | `react_tools.py` | user_input, visit_no, history | react_trace, react_summary, resolved_visit_no |
| retrieve_regulations | `nodes.py` | user_input | retrieved_rules（Top6 条文） |
| aggregate_context | `nodes.py` | visit_no/resolved_visit_no | clinical_scope, qc_bundle（含正文+预检） |
| make_plan | `planner.py` | intent, qc_bundle | plan（维度/标签/说明） |
| generate_answer | `nodes.py` | 全部上下文 | answer, semantic_findings, summary, model_used |
| persist_report | `nodes.py` | bundle, findings, answer | report_id, report_uuid, score, grade |

## 4. 图状态（State）设计

代码锚点：`app/agents/record_qc/state.py::QcGraphState`

| 通道 | 类型 | 生产者 | 消费者 | 说明 |
|---|---|---|---|---|
| user_input / session_uuid / agent_id / model_name | str | API | 全部 | 请求级输入 |
| visit_no | str | API（前端绑定） | ReAct/聚合 | 显式 HIS 住院号 |
| history_messages | list[dict] | 编排器 | ReAct/生成 | 近 8 轮对话 |
| react_trace | list[dict] | ReAct | done 事件 | 工具调用轨迹（可观测） |
| resolved_visit_no | str | ReAct | 聚合 | 从对话中自动解析的住院号 |
| intent | str | 意图节点 | 计划/生成/落库 | 意图分类 |
| plan | dict | 计划节点 | 生成/落库 | 动态检查计划 |
| retrieved_rules | list[dict] | RAG | 生成 | 规范条文 |
| clinical_scope / qc_bundle | dict | 聚合 | 计划/生成/落库 | 住院 bundle |
| answer | str | 生成 | API/落库 | Markdown 报告 |
| semantic_findings | list[dict] | 生成（JSON 抽取） | 落库 | 结构化语义问题 |
| report_id/report_uuid/score/grade | — | 落库 | done 事件 | 报告产物 |

> 经验：**所有节点需要读取的键必须在 `TypedDict` 状态中声明**。LangGraph 只为已声明通道建立 reducer，未声明的返回键会被静默丢弃——本项目开发中曾因 `semantic_findings` 未声明导致下游落库读不到问题列表，补声明后修复。

## 5. 条件路由的现状与扩展点

当前图为线性（住院质检是主路径），但已预留两类条件分支的扩展位置：
- `make_plan` 节点已对 `intent != quality_check` 或无 bundle 的情况返回 `plan=None`，后续可改为图级条件边：
  `make_plan → quality_check ? generate_report : generate_answer`；
- `react_tools` 内已实现"多候选 → 请求用户澄清"的语义，后续可接入 LangGraph `interrupt()` 实现 human-in-the-loop 挂起/恢复。

## 6. 平台编排器的附加职责

除路由与调子图外，`orchestrator.py` 还负责：
1. **记忆注入**：从 MySQL 读历史、剔除当前轮后放入 `history_messages`；
2. **工作态记忆**：子图执行完后把 resolved_visit_no/clinical_scope/intent 写入 Redis（key `agent_state:{session_uuid}`，TTL 2 小时）；
3. **产物整形**：把图输出映射为 API 统一字段（answer/score/grade/report_uuid/react_trace）；
4. **日志埋点**：记录路由目标、模型就绪状态、历史条数。

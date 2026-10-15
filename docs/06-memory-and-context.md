# 06 · 上下文记忆设计

平台采用"**短期对话记忆 + 工作态记忆 + 住院 bundle 上下文**"三层上下文结构。

## 1. 三层记忆总览

```mermaid
flowchart TB
    subgraph L1["① 短期对话记忆（多轮追问）"]
        H1[MySQL chat_message<br/>最近 8 轮 持久化] --> H2[编排器注入 history_messages]
    end
    subgraph L2["② 工作态记忆（跨轮任务上下文）"]
        W1[Redis agent_state:uuid<br/>visit_no/scope/intent TTL 2h]
    end
    subgraph L3["③ 任务上下文（当次质检证据）"]
        B1[HIS Bundle<br/>患者+文书元数据+正文+确定性预检]
        B2[RAG 条文]
        B3[质检计划 Plan]
    end
    H2 --> LLM[DeepSeek]
    W1 -.下一轮召回 visit_no.-> B1
    B1 & B2 & B3 --> LLM
```

代码：`app/agents/memory.py`、`app/his/bundle.py`

## 2. 短期对话记忆

### 2.1 存取方式
- 持久化：用户消息与助手回复实时写入 MySQL `chat_message`（见 `app/api/v1/chat.py`）；
- 读取：`load_conversation_history(session_uuid)` 取最近 `HISTORY_TURNS=8` 轮（16 条），按时间正序返回；
- 转换：`history_to_llm_messages()` 转为 LangChain 的 `HumanMessage/AIMessage`。

### 2.2 当前轮去重
用户消息在调用编排器**之前**已入库，若直接读历史会把当前问题重复注入。编排器（`orchestrator.py`）做了处理：

```python
if history[-1].role == "user" and history[-1].content == current_input[:2000]:
    history = history[:-1]   # 剔除当前轮
```

（历史读取时统一截断到 2000 字，比较口径一致。）

### 2.3 窗口控制
- 仅保留最近 8 轮，控制 token 成本与延迟；
- 历史 user 文本截 2000 字、历史 AI 文本截 4000 字（旧报告很长时只保留摘要性前部）。

### 2.4 实测
同一连续会话：第一轮"抢救记录几小时补记"→ 第二轮"那首次病程记录呢？"，模型正确理解代词指代，答出"8 小时 + 《病历书写基本规范》"，证明多轮上下文贯通。

## 3. 工作态记忆（Redis）

`save_working_state()` 在每轮结束时写入 key `agent_state:{session_uuid}`：

| 字段 | 含义 |
|---|---|
| visit_no | 本轮（ReAct 或绑定）解析出的住院号 |
| clinical_scope | 住院摘要（患者/科室/文书数/预检数） |
| last_intent | 最近一次意图 |

- TTL 7200 秒；读取失败不阻断主流程（warning 降级）；
- 用途：下一轮即使前端没传 visit_no，也能召回"正在查哪次住院"；也为后续"跨轮整改跟踪"提供状态基础。
- 会话创建时另写 `session:{uuid}` 缓存（会话元信息，见 `app/infra/redis.py::cache_set`）。

## 4. 任务上下文：住院 Bundle（核心）

这是质检质量的关键。代码：`app/his/bundle.py::build_visit_bundle(visit_no)`

### 4.1 Bundle 内容

```json
{
  "visit": { "患者/科室/医生/入出院时间/标签..." },
  "document_total": 30,
  "category_summary": { "入院记录": 1, "首次病程记录": 1, "知情同意书": 7, "...": 0 },
  "documents": [ { "30份文书的元数据清单(类别/时间/状态/字数)" } ],
  "core_document_with_content": 15,
  "content_truncated": false,
  "deadline_findings": [ { "确定性预检问题" } ],
  "contents": [ { "15份核心文书的纯文本正文" } ]
}
```

### 4.2 上下文窗口管理（防 token 溢出）

一次住院 30 份文书正文可能数万字，做了两级截断：

| 限制 | 值 | 位置 |
|---|---|---|
| 单份文书正文字数 | 3000 字（PER_DOC_CHAR_LIMIT） | repository.get_document_contents |
| 单次质检正文总量 | 24000 字（TOTAL_CONTENT_CHAR_LIMIT） | bundle 装配 |

保序策略：文书按类别优先级装配，优先级（`CONTENT_PRIORITY`）：

```
入院记录 → 首次病程 → 上级查房 → 日常病程 → 抢救 → 手术 → 出院
→ 会诊 → 转科 → 输血 → 知情同意 → 其他 → 护理/事务
```

即容量不足时优先保留诊断、病史、病程、出院等核心病历，护理评估/告知书靠后；截断时在提示词中显式告知模型"部分文书未纳入"。

### 4.3 文书归类过滤
HIS 文书名带模板后缀（"入院记录【内科通用-2024】"），用 `app/his/document_taxonomy.py` 的正则归一为 11 个核心类别 + 护理/事务类；正文只加载核心医生病历，避免 13 份护理评估表稀释上下文。

### 4.4 正文三级兜底
HIS 的 ETL 表结构会变更（开发中实际遇到 `emr_blws_med_record_data.original_content` 列被删除）。正文获取顺序：
1. data 表 `content`（解析原文）；
2. 主表 `content`；
3. 主表 `original_content`。

## 5. 提示词中的上下文装配顺序

生成节点（`nodes.py::_build_qc_prompt`）按固定顺序拼装，信息层次清晰：

```
【住院基本信息】        ← bundle.visit
【系统确定性预检结论】   ← bundle.deadline_findings（强制采信）
【本次质检计划】        ← plan 节点产物
【RAG 检索到的规范依据】 ← Milvus 召回条文
【本次住院核心文书正文】 ← bundle.contents（截断后的真实正文）
【用户任务】            ← 当轮问题
+ System: QC_SYSTEM_PROMPT（角色/原则/输出结构/口径约束）
+ history: 最近 8 轮对话
```

## 6. 记忆设计的边界与后续

- 当前未做**长期记忆**（跨会话的患者历史住院画像、医生习惯性缺陷画像）；数据层已预留 chart_no（多次住院不变）与医师字段，可作为后续长期记忆聚合键；
- 当前未做摘要压缩记忆（summarization）；8 轮窗口对当前场景足够，长会话可扩展为"旧轮次滚动摘要 + 近窗原文"；
- 向量库目前只存规范条文，后续可扩展"历史缺陷记忆向量库"辅助相似问题召回。

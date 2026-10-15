# 03 · ReAct 与 Function Calling 设计

## 1. 为什么需要 ReAct

病历质检不是"拿到 prompt 直接答"：用户常以自然语言给线索（"帮我查一下孙玉兰那次住院的病历"），Agent 需要**自主判断缺什么信息 → 调 HIS 函数取数 → 观察结果 → 再决策**，这正是 ReAct（Reason + Act）模式。

系统在 `react_tools` 节点内实现一个受控的 ReAct 循环（LangGraph 主图中的一个节点，内部多轮 tool calling）。

代码锚点：`app/agents/record_qc/react_tools.py`

## 2. ReAct 循环时序

```mermaid
sequenceDiagram
    autonumber
    participant N as react_tools 节点
    participant LLM as DeepSeek
    participant REG as 工具注册中心
    participant HIS as HIS 只读函数/数据库

    N->>N: 已绑定 visit_no? → 是：确定性短路(0次调用)
    N->>LLM: System(ReAct规则+工具schema) + 历史 + 用户问题
    loop 最多 MAX_TOOL_STEPS=4 轮
        LLM-->>N: AIMessage(tool_calls=[...]) 或最终文本
        alt 有 tool_calls
            loop 每个 call
                N->>REG: invoke_tool(name, args)
                REG->>HIS: 执行对应只读函数
                HIS-->>REG: dict 结果
                REG-->>N: JSON 观测(截断6000字符)
                N->>N: 记录 trace{step,tool,args,result}
                N->>LLM: ToolMessage(observation)
            end
        else 无 tool_calls
            LLM-->>N: 最终小结文本 → 退出循环
        end
    end
    N->>N: 从参数/结果提取 resolved_visit_no
```

## 3. 工具注册中心

代码锚点：`app/tools/registry.py`

工具不是硬编码在 Agent 里，而是用装饰器注册到统一中心：

```python
@tool_function(
    name="search_his_admission",
    description="按住院号/病案号/姓名检索 HIS 住院，返回候选列表",
    parameters={"type": "object", "properties": {...}, "required": ["keyword"]},
    tags=["clinical"],
)
async def search_his_admission(keyword: str) -> dict: ...
```

- `RegisteredTool`：保存 name/description/JSON Schema 参数/handler；
- `langchain_tool_specs()`：生成 OpenAI function-calling 规格（`{"type":"function","function":{...}}`），
  直接传给 `llm.bind_tools(specs)`；
- `invoke_tool(name, **kwargs)`：按名异步执行真实 handler，带统一异常兜底（错误也以 JSON 观测回灌给模型）。

## 4. 当前注册的 HIS 函数

代码锚点：`app/tools/clinical_tools.py`

| 函数名 | 入参 | 作用 |
|---|---|---|
| search_his_admission | keyword | 按住院号/病案号/姓名检索候选住院（10 条上限） |
| fetch_admission_overview | visit_no | 取一次住院基本信息（患者/科室/主治/时间/状态） |
| list_admission_documents | visit_no | 列本次住院全部有效文书（类别/case_time/提交状态/正文字数） |
| get_document_content | visit_no, med_record_id | 取单份文书纯文本正文 |

函数与 RAG/其他能力解耦：它们只负责"取数"，是否使用、如何串联由 LLM 在 ReAct 中决定；同时这些函数也能被后端确定性流程直接复用（聚合节点即直接调 repository）。

## 5. 成本与稳定性控制

ReAct 最大的风险是**模型反复调工具导致时延爆炸**。本项目开发中实测到模型在已提供全部信息时仍发起 11 次调用，因此加了三道闸：

1. **确定性短路**：`state.visit_no` 已存在时节点直接返回，不进模型循环（0 次调用，实测把质检时延显著降低）；
2. **提示词硬约束**：未绑定时最多 search 1 次 + list 1 次，禁止逐份 get_document_content（正文由系统聚合统一加载）；
3. **步数上限**：`MAX_TOOL_STEPS = 4`，防止无限循环。

其他工程处理：
- 观测 JSON 截断到 6000 字符，防止撑爆上下文；
- 工具异常不中断图，错误信息作为 observation 让模型自行纠偏；
- 单候选自动解析 visit_no，多候选返回让用户澄清（不猜测）。

## 6. 可观测性

每一步工具调用都写入 `react_trace`：

```json
{"step": 1, "tool": "search_his_admission", "args": {"keyword": "孙玉兰"}, "result": {...}}
```

经编排器透传到 SSE `done` 事件的 `tool_steps`（调用次数），完整轨迹在服务端日志与状态中可见，便于审计"模型到底调了哪些数、看到了什么"。

## 7. 与"假工具循环"的区别

本实现的工具是**真实生效**的：LLM 选择函数与参数，执行的是直连 HIS 生产只读库的 Python 函数，返回真实患者/文书数据；后续 RAG 与报告生成使用的就是同一份数据通道，不存在"演示用 mock"。

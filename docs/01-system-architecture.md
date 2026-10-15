# 01 · 系统总体架构

## 1. 分层架构图

```mermaid
flowchart TB
    subgraph Client["前端层（Vue3 Harness）"]
        UI1["对话工作台<br/>住院选择器 / 模型切换 / SSE"]
        UI2["质控规范知识库<br/>语义检索 / 条文管理"]
        UI3["质检报告台账<br/>评分评级 / 缺陷明细"]
        UI4["基础设施状态"]
    end

    subgraph Gateway["接入层（FastAPI :8000）"]
        API["REST /api/v1<br/>health · meta · chat · knowledge · his · qc-reports"]
        SSE["SSE /chat/stream<br/>token · done · error"]
    end

    subgraph Agent["Agent 层（LangGraph）"]
        ORC["平台编排器 PlatformOrchestrator<br/>路由 · 记忆注入 · 工作态"]
        REG["Agent 注册表<br/>record_qc(上线) + 3 预留槽位"]
        GRAPH["病历质检子图<br/>意图→ReAct→RAG→聚合→计划→生成→落库"]
        TOOLS["工具注册中心<br/>4 个 HIS function"]
    end

    subgraph Cap["能力层"]
        RAG["RAG<br/>bge 向量 + Milvus"]
        HISB["住院 Bundle<br/>聚合 + 确定性预检"]
        SCORE["评分引擎<br/>扣分 / 甲乙丙"]
        LLM["模型工厂<br/>DeepSeek / Qwen 可切换"]
    end

    subgraph Data["数据层（虚拟机 10.211.55.4）"]
        DB1[("MySQL medical_agent<br/>会话/规范/报告")]
        DB2[("MySQL HIS 只读<br/>db_emr_zhangzhou")]
        ES[("Elasticsearch 8.5.1")]
        RDS[("Redis 7<br/>会话缓存/工作态")]
        MIL[("Milvus 2.6.25<br/>qc_rules 向量")]
        MIN[("MinIO<br/>Milvus 对象存储")]
    end

    UI1 & UI2 & UI3 & UI4 --> API
    UI1 --> SSE
    API --> ORC
    SSE --> ORC
    ORC --> REG --> GRAPH
    GRAPH --> TOOLS
    GRAPH --> RAG & HISB & SCORE & LLM
    TOOLS --> DB2
    RAG --> MIL
    HISB --> DB2
    SCORE --> DB1
    LLM --> EXT["DeepSeek Cloud / 私有化 Qwen"]
    API --> DB1 & RDS & ES
    MIL --> MIN
```

## 2. 后端分层与代码映射

| 层 | 目录 | 关键文件 | 职责 |
|---|---|---|---|
| 接入 | `app/api/v1/` | `chat.py` `his.py` `knowledge.py` `reports.py` `health.py` | REST/SSE，参数校验，统一响应包装 `ApiResponse` |
| 编排 | `app/agents/` | `orchestrator.py` `registry.py` `base.py` | 平台路由、Agent 注册、记忆注入 |
| Agent 图 | `app/agents/record_qc/` | `agent.py` `nodes.py` `react_tools.py` `planner.py` `prompts.py` `state.py` | 病历质检 LangGraph 子图 |
| 工具 | `app/tools/` | `registry.py` `clinical_tools.py` | function calling 注册中心与 HIS 函数 |
| RAG | `app/rag/` | `retriever.py` `vector_store.py` `knowledge_base.py` `seed_rules.py` | 检索、Milvus 封装、版本化枚举、种子条文 |
| 嵌入 | `app/llm/` | `factory.py` `embedder.py` | LLM/Embedding 模型工厂与多模型配置 |
| HIS | `app/his/` | `repository.py` `bundle.py` `deadline_check.py` `models.py` `document_taxonomy.py` | 只读数据访问、住院聚合、时限预检 |
| 报告 | `app/services/` | `qc_scoring.py` `qc_report_service.py` `admission_aggregator.py` | 评分、报告持久化 |
| 设施 | `app/infra/` | `mysql.py` `his_mysql.py` `elasticsearch.py` `redis.py` `milvus.py` | 五类存储客户端，懒加载/可降级 |
| 配置 | `app/core/` | `config.py` `logging.py` | pydantic-settings 读取 `.env` |

## 3. 一次住院质检请求的生命周期

```mermaid
sequenceDiagram
    autonumber
    participant U as 用户(浏览器)
    participant API as FastAPI
    participant O as 平台编排器
    participant G as 质检 LangGraph 子图
    participant HIS as HIS只读库
    participant MV as Milvus+RAG
    participant LLM as DeepSeek
    participant DB as 业务库/Redis

    U->>API: POST /chat/sessions {visit_no}
    API->>DB: 落会话(绑定visit_no) + 缓存
    U->>API: POST /chat/stream {"请对整份病历质检"}
    API->>DB: 存用户消息
    API->>O: orchestrator.run(payload)
    O->>DB: 载入近8轮历史(去重当前轮)
    O->>G: ainvoke(状态)
    G->>LLM: ① 意图识别 → quality_check
    G->>G: ② ReAct（已绑定则短路）
    G->>MV: ③ RAG 检索规范 Top6
    G->>HIS: ④ 聚合 visit：基本信息+30份文书元数据
    G->>HIS:    15份核心文书正文(三级兜底)
    G->>G:    确定性预检(24h/8h/48h/6h)
    G->>LLM: ⑤ Planning 动态维度计划
    G->>LLM: ⑥ 生成 Markdown 报告(记忆+计划+条文+事实+正文)
    G->>LLM: ⑦ JSON 模式抽取语义问题
    G->>G: ⑧ 评分引擎汇总扣分评级
    G->>DB: ⑨ 报告+缺陷明细落库
    G-->>O: 完整结果(含score/grade/report_uuid)
    O->>DB: 写 Redis 工作态(visit_no/scope)
    loop 流式
        API-->>U: SSE token 分块
    end
    API->>DB: 存助手回复
    API-->>U: SSE done{score,grade,report_uuid,tool_steps}
```

## 4. 进程与部署拓扑

- 本机（开发机 Mac）：FastAPI（:8000）+ Vite Dev（:5173）+ 本地 bge 模型推理（CPU）。
- 虚拟机 `10.211.55.4`（Parallels，7.7G 内存）：
  - MySQL 8.0（:3306）：业务库 + HIS 库 + dataease 等既有容器；
  - Elasticsearch 8.5.1（:9200）、Redis 7（:6379）；
  - Milvus Standalone（:19530/:9091）+ etcd + 复用既有 MinIO（:9000，bucket `milvus-medical`）。
- 外部：DeepSeek Cloud（`https://api.deepseek.com`）；HuggingFace 镜像（hf-mirror.com，模型缓存到本机）。

## 5. 关键架构决策

1. **业务库与 HIS 库物理隔离**：独立 engine/会话工厂，应用对 HIS 只读，避免污染生产 EMR（`app/infra/his_mysql.py`）。
2. **确定性事实不交给 LLM 计算**：时间差、缺失项用 Python 计算并强制模型采信，LLM 只做语义判断（`app/his/deadline_check.py`）。
3. **Embedding 本地化**：DeepSeek 不提供 embedding 接口，采用 bge-small-zh 本地推理，零 API 成本且数据不出院。
4. **所有外部依赖可降级**：LLM/Milvus/Embedding 不可用时主流程不崩，返回占位或缩减能力（各 infra 与 retriever 均有降级分支）。
5. **配置即环境变量**：模型、存储全部经 `.env` 注入，上线切换 Qwen3.8 无需改代码。

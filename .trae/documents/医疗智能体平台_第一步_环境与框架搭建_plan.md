# 医疗健康 Multi-Agent 平台 — 第一步：开发环境与框架搭建 实施计划

## 一、需求与调研结论

### 需求来源（README.md 原 readmi.md）
- 目标平台：医疗健康 Multi-Agent 智能体平台，未来含 4 个 Agent（病历文书质检、智能问诊、用药咨询、体检报告解读），当前只实现第 1 个【病历文书质检 Agent】，但**架构必须按 Multi-Agent 平台设计**，可扩展。
- 后端：Python + FastAPI；AI 编排：LangGraph / LangChain，支持按用户输入自动路由不同模型、function calling 自定义函数、RAG 知识库检索。
- 前端：Vue3 网页版，对话式 agent harness 风格。
- 存储分工：
  - MySQL：患者数据、住院就诊、文书键值/元数据
  - Elasticsearch：文书详情内容
  - Redis：会话缓存
  - Milvus：质控规则/规范向量知识库
- 核心业务对象：以"患者 + 一次住院"为单位聚合全部文书与临床数据（而非单文书检查）。
- 规范知识库（病历书写基本规范、浙江省住院病历评分表、国家电子病历规范、院内规则）须版本化、可维护、可扩展（第一步只建抽象层）。

### 环境调研（已实测）
| 项 | 结果 |
|---|---|
| 本机 Python | 3.11.5 ✅ |
| 本机 Node / npm | v22.16.0 / 10.9.2 ✅ |
| 本机 Docker / docker-compose / git | 均可用 ✅ |
| MySQL 10.211.55.4:3306 | 端口可达 ✅（root/Cdb930823） |
| Redis 10.211.55.4:6379 | 端口可达 ✅（密码 mkb@redis.prd） |
| ES 10.211.55.4:9200 | 端口可达，但 elastic/elastic 返回 401 ⚠️（用户将提供新密码） |
| Milvus 10.211.55.4:19530 | 未部署 ❌（本步在虚拟机补部署） |
| 现有 MinIO 10.211.55.4:9000 | 用户已部署（admin/Mkb.001@2023），Milvus 复用，不重复安装 |

### 用户已确认的决策
1. Milvus：部署到虚拟机，复用现有 MinIO（docker-compose 仅新增 etcd + milvus）。
2. 后端依赖：venv + requirements.txt。
3. 前端 UI：Vite + Vue3 + TS + Element Plus。
4. ES：用户提供新密码，写入 gitignored 的 `.env`。

## 二、目标产物（第一步交付范围）

1. `readmi.md` 重命名为 `README.md`（内容保留）。
2. 后端可运行骨架：配置中心、四大存储客户端、健康检查 API、Multi-Agent 注册机制、LangGraph 编排骨架、模型工厂（多模型可配置）、function calling 工具注册中心、RAG 检索抽象层、病历质检 Agent 占位图。
3. 前端可运行骨架：harness 风格对话界面（Agent 侧栏 + 消息流 + 输入区）、模型选择、SSE 流式对接、存储健康状态页。
4. 虚拟机 Milvus Standalone 部署完成（etcd + milvus，外接现有 MinIO）。
5. MySQL 建库 + 核心表结构脚手架（患者/住院/文书元数据/会话）。
6. 全链路联通验证：后端 health 四个存储全部 ok；前端页面可打开、可发消息并收到流式占位回复。

**第一步不做**：真实质控规则入库、真实文书导入、真实 LLM prompt 调优、账号权限体系（后续步骤）。

## 三、目录结构（计划创建）

```
multi_medical_agent/
├── README.md                        # 由 readmi.md 重命名
├── .gitignore
├── deploy/
│   └── milvus/
│       └── docker-compose.yml       # etcd + milvus（external MinIO），传到虚拟机执行
├── backend/
│   ├── requirements.txt
│   ├── .env.example                 # 配置模板（可提交）
│   ├── .env                         # 真实密码（gitignore）
│   ├── run.sh
│   ├── scripts/
│   │   └── init_mysql.py            # 建库 + 建表（create_all）
│   └── app/
│       ├── main.py                  # FastAPI 入口：CORS、路由、生命周期
│       ├── core/
│       │   ├── config.py            # pydantic-settings 读取 .env
│       │   └── logging.py
│       ├── infra/                   # 基础设施层
│       │   ├── mysql.py             # SQLAlchemy async engine/session
│       │   ├── elasticsearch.py     # AsyncElasticsearch
│       │   ├── redis.py             # redis.asyncio
│       │   └── milvus.py           # pymilus 连接（懒加载，缺失时降级）
│       ├── models/                  # ORM 模型
│       │   ├── base.py              # Declarative Base + 公共字段 mixin
│       │   ├── patient.py           # 患者、住院就诊(admission)
│       │   ├── medical_document.py  # 文书元数据（正文在 ES）
│       │   └── chat_session.py      # 会话/消息元数据（缓存用 Redis）
│       ├── schemas/                 # Pydantic I/O 模型
│       │   ├── chat.py
│       │   └── common.py
│       ├── api/
│       │   └── v1/
│       │       ├── router.py
│       │       ├── health.py        # GET /api/v1/health 四存储探活
│       │       ├── chat.py          # 会话创建 + SSE 流式对话
│       │       └── meta.py          # Agent 列表、可选模型列表
│       ├── agents/                  # ★ Multi-Agent 平台层
│       │       ├── base.py          # BaseAgent（name/description/graph 工厂）
│       │       ├── registry.py      # Agent 注册表（4 个槽位，当前 1 个启用）
│       │       ├── orchestrator.py  # LangGraph 编排：意图识别 → Agent 路由
│       │       └── record_qc/       # 病历文书质检 Agent
│       │           ├── state.py     # GraphState（含 patient_id/admission_id）
│       │           ├── graph.py     # 图定义：路由→知识检索→工具调用→生成
│       │           ├── nodes.py     # 各节点实现（第一步为可运行占位逻辑）
│       │           └── prompts/
│       ├── llm/
│       │       └── factory.py       # 按名称构建模型实例（OpenAI 兼容，多模型）
│       ├── tools/                   # ★ function calling 自定义函数
│       │       ├── base.py          # 工具描述/注册协议
│       │       ├── registry.py
│       │       └── clinical_tools.py# 示例：取住院信息/列出本次住院全部文书
│       ├── rag/
│       │       ├── knowledge_base.py# 规范知识库版本抽象（版本号/生效状态）
│       │       ├── vector_store.py  # Milvus 集合封装（embedding + 检索）
│       │       └── retriever.py     # RAG 检索器（未配置时返回空，不阻断）
│       └── services/
│           └── admission_aggregator.py # "患者+一次住院"数据聚合接口骨架（MySQL+ES）
└── frontend/
    ├── package.json / vite.config.ts / tsconfig.json / index.html
    └── src/
        ├── main.ts / App.vue
        ├── router/index.ts
        ├── stores/chat.ts           # pinia：会话、消息流、模型选择
        ├── api/http.ts              # axios 实例
        ├── api/chat.ts              # SSE 流式请求封装(fetch + ReadableStream)
        ├── layouts/HarnessLayout.vue# 三栏 harness 布局
        ├── components/
        │   ├── AgentSidebar.vue     # 4 个 Agent（仅病历质检可用，其余"即将上线"）
        │   ├── MessageBubble.vue
        │   ├── ChatInput.vue
        │   └── ModelSelector.vue
        └── views/
            ├── ChatView.vue
            └── HealthView.vue       # 四存储连接状态
```

## 四、实施步骤（按依赖顺序）

### 步骤 0：重命名
0.1 `readmi.md` → `README.md`，内容原样保留。

### 步骤 1：虚拟机部署 Milvus（复用现有 MinIO）
1.1 通过 SSH（root/Cdb930823，使用 expect 免交互；macOS 无 sshpass 时用系统自带 expect）巡检虚拟机：`docker ps`、现有 MinIO 容器名/网络、端口占用（19530/2379/9530）。
1.2 编写 `deploy/milvus/docker-compose.yml`：仅 `etcd` + `milvus-standalone` 两个服务；Milvus 配置（挂载 milvus.yaml 或环境变量）指向**外部 MinIO**：
- address 取 MinIO 容器所在 docker 网络内的容器名（巡检后确定；若网络不通则用宿主网关 IP 10.211.55.4:9000）
- accessKey `admin` / secretKey `Mkb.001@2023` / bucket `milvus-medical` / useSSL false
- 镜像固定 Milvus v2.5.x 稳定版（与 pymilvus 2.5 对齐）
1.3 用一次性 `minio/mc` 容器在现有 MinIO 创建 bucket `milvus-medical`。
1.4 上传 compose 到 `/opt/milvus/`，`docker compose up -d`，验证 `curl 10.211.55.4:9530/healthz` 与宿主侧 19530 连通。

### 步骤 2：后端骨架
2.1 创建 venv（`backend/.venv`）与 `requirements.txt`：fastapi、uvicorn[standard]、langchain、langchain-core、langchain-openai、langgraph、pymilvus、sqlalchemy[asyncio]、aiomysql、elasticsearch[async]（8.x）、redis、pydantic、pydantic-settings、python-dotenv、sse-starlette。
2.2 `.env.example` / `.env`：MySQL/ES/Redis/Milvus 连接串、LLM 模型配置（JSON 数组，支持多个 OpenAI 兼容端点：name/base_url/api_key/model）、CORS、默认 Agent。
2.3 `core/config.py` 配置加载；`infra/` 四个客户端，连接参数集中、支持懒加载与探活。
2.4 ORM 模型（patient / admission / medical_document / chat_session / chat_message），`scripts/init_mysql.py` 建库 `medical_agent`（utf8mb4）并 create_all。
2.5 `llm/factory.py`：按配置名生成 ChatOpenAI（base_url 可指向本地模型），无配置时返回 None 并降级。
2.6 `tools/`：注册中心 + 2 个临床示例函数（查询住院基本信息、列出本次住院文书清单），供后续 bind_tools。
2.7 `rag/`：Milvus 集合封装 + 规范知识库版本化抽象（collection 名含版本/knowledge 元数据表），第一步检索器可返回空结果。
2.8 `agents/`：BaseAgent 协议、registry（注册 record_qc，其余 3 个占位 disabled）、orchestrator 用 LangGraph 实现"意图识别→Agent 路由"总图；record_qc 子图节点：意图理解 → RAG 规范检索 → 临床工具调用 → 结论生成。未配置 LLM 时走确定性占位分支（保证可运行、可流式）。
2.9 API：`/api/v1/health`（逐项探活并返回状态+版本）、`/api/v1/meta/agents`、`/api/v1/meta/models`、`/api/v1/chat/sessions`、`/api/v1/chat/stream`（SSE，事件：token/done/error）。
2.10 `main.py` 注册路由+CORS+生命周期客户端管理；`run.sh` 一键启动（uvicorn --reload，端口 8000）。

### 步骤 3：前端骨架
3.1 Vite 创建 vue-ts 工程于 `frontend/`，加 Element Plus、@element-plus/icons-vue、pinia、vue-router、axios。
3.2 封装 axios（baseURL `/api/v1`，vite proxy 到 127.0.0.1:8000）与 SSE fetch 流式解析。
3.3 HarnessLayout：左侧 Agent 侧栏（病历质检可用，其余置灰"即将上线"）；中间消息区（气泡/流式渲染/Markdown）；底部输入区；顶部模型下拉（来自 /meta/models）。
3.4 HealthView：卡片展示 MySQL/ES/Redis/Milvus/LLM 状态。
3.5 pinia chat store：多会话、流式追加、错误提示。

### 步骤 4：联调与验证
- 后端：`init_mysql.py` 执行成功；uvicorn 启动；`/api/v1/health` 四项 ok（ES 用新密码；Milvus ok）。
- 前端：`npm run dev` 启动，页面渲染；健康页全绿；对话页发送消息收到 SSE 流式占位回复；切换 Agent 仅病历质检可选。
- OpenAPI `/docs` 可访问。

## 五、依赖与注意事项

- pymilvus 与 Milvus Server 均用 2.5.x，避免 gRPC 协议不兼容。
- ES 8.x Python 客户端对应服务端 8.x（部署时确认虚拟机 ES 版本）。
- 复用外部 MinIO 时，Milvus 容器与 MinIO 容器需网络互通（巡检 docker 网络后决定用容器名还是宿主 IP）。
- 真实密钥仅写入 `backend/.env`，`.env.example` 只放占位；`.gitignore` 覆盖 `.env`、`.venv`、`node_modules`、`dist`、`__pycache__`。
- LLM Key 当前可能缺失：编排图必须"无 Key 可降级运行"，不阻塞框架验证；后续配置即插即用。
- LangChain/LangGraph 版本演进快，requirements 固定经过验证的版本区间。

## 六、风险与应对

| 风险 | 应对 |
|---|---|
| ES 新密码仍认证失败 | health 明确返回 401 细节；协助排查服务端；不影响其余三项验证 |
| 复用现有 MinIO 网络/权限不通 | 备选：单独起一个 MinIO 容器映射不同端口（如 19000）专供 Milvus |
| SSH 免交互受限（无 sshpass） | 使用 macOS 自带 expect 脚本；必要时生成临时 SSH 公钥 |
| 未配置 LLM 无法跑真实链路 | 占位节点 + SSE 模拟流式，保证端到端通路；配置 Key 后自动切换真实模型 |
| Milvus 镜像 tag 拉取失败 | 部署时从 Docker Hub 确认可用 v2.5.x tag 后固定 |

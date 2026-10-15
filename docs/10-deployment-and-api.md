# 10 · API、部署与运维

## 1. HTTP 接口清单（前缀 /api/v1）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 六组件健康检查（mysql/his_mysql/elasticsearch/redis/milvus/llm） |
| GET | `/meta/agents` | Agent 列表（含启用状态） |
| GET | `/meta/models` | 可用模型列表（含 configured 标记） |
| GET | `/meta/llm-config` | LLM 配置详情（api_key 掩码） |
| PUT | `/meta/llm-config` | 更新 LLM 配置（写 .env + 热生效） |
| POST | `/meta/llm-config/test` | 测试单个模型端点连通性（不保存） |
| POST | `/chat/sessions` | 创建会话（可带 visit_no 绑定住院） |
| POST | `/chat/stream` | SSE 对话（token/done/error 事件） |
| GET | `/knowledge/rules` | 规范条文分页（source/keyword/need_confirm 过滤） |
| GET | `/knowledge/sources` | 规范来源与版本分组统计 |
| GET | `/knowledge/search?q=&top_k=` | RAG 语义检索 |
| GET | `/his/search?keyword=` | HIS 住院检索（住院号/病案号/姓名） |
| GET | `/his/visit/{visit_no}/bundle` | 住院 bundle 预览（元数据+预检，不含正文） |
| GET | `/qc-reports?visit_no=&page=` | 质检报告台账 |
| GET | `/qc-reports/{report_uuid}` | 报告详情（含 findings/plan/markdown） |

接口文档：服务启动后访问 `http://127.0.0.1:8000/docs`（Swagger UI）。
统一响应：`{"code":0,"message":"ok","data":...}`（`app/schemas/common.py`）。

## 2. SSE 协议

`POST /chat/stream`（`text/event-stream`）：

| 事件 | data 字段 |
|---|---|
| token | 文本分片（前端逐片拼接，模拟打字机） |
| done | agent_id/intent/model_used/retrieved_rules/clinical_scope/**report_uuid/score/grade**/tool_steps |
| error | 错误描述 |

> 当前实现为"整段生成后分块推送"（18 字/片，12ms 间隔），已满足流式体验；
> 后续可改为直接消费 LLM token 流（LangChain astream）实现真正逐 token 输出。

## 3. 本地启动

```bash
# 后端（backend/）
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # 填入真实连接信息与 LLM key
.venv/bin/python scripts/init_mysql.py     # 建库建表
.venv/bin/python scripts/ingest_qc_rules.py # 规范条文入库(首次会下载 bge 模型)
./run.sh                       # uvicorn --reload :8000

# 前端（frontend/）
npm install
npm run dev                    # :5173
```

## 4. 虚拟机 Milvus 部署

文件：`deploy/milvus/docker-compose.yml`（在 10.211.55.4 执行）

- 服务：etcd v3.5.16 + milvus v2.6.25（显式 `MQ_TYPE=rocksmq`）；
- 对象存储：复用既有 MinIO（`MINIO_ADDRESS=host.docker.internal:9000`，bucket `milvus-medical`）；
- 端口：19530（SDK）、9091（健康，2.6 版本）；
- 前置：虚拟机内存 ≥ 8GB；bucket 预先创建。

```bash
cd /opt/milvus && docker compose up -d
```

部署踩坑记录（避免重复踩）：
1. 不要挂载裁剪版 milvus.yaml——会整体替换镜像内默认配置，应用环境变量覆盖连接项；
2. 2.6 若异常回退 kafka 会因无 broker 导致数据面不就绪，显式 `MQ_TYPE=rocksmq` 并清空脏数据目录；
3. 健康检查用 9091 而非 9530；SDK 用 19530；
4. 日志里 localhost:9092 的 kafka producer 报错为非致命噪音，不影响 rocksmq 服务。

## 5. 配置项（.env）

| 配置 | 说明 |
|---|---|
| MYSQL_* / HIS_DATABASE | 业务库与 HIS 只读库 |
| ES_HOSTS / ES_USER / ES_PASSWORD | Elasticsearch |
| REDIS_URL | Redis |
| MILVUS_ENABLED / MILVUS_HOST/PORT / MILVUS_COLLECTION_QC_RULES / MILVUS_VECTOR_DIM | 向量库 |
| LLM_MODELS | **JSON 数组**，可配多个模型（name/model/base_url/api_key/temperature） |
| LLM_DEFAULT_MODEL | 默认模型名 |
| EMBEDDING_PROVIDER | local（bge）或 openai |
| EMBEDDING_LOCAL_MODEL | BAAI/bge-small-zh-v1.5 |
| CORS_ORIGINS | 前端来源白名单 |

## 6. 模型切换：DeepSeek → 私有化 Qwen3.8

所有模型经 `app/llm/factory.py` 按 name 构造（OpenAI 兼容协议），有两种配置方式：

**方式一（推荐，运维零命令行）**：前端「基础设施状态 → LLM 模型配置 → 编辑配置」，
在对话框中新增/编辑模型（显示名/模型名/Base URL/API Key/温度），可先"测试连接"再"保存并生效"；
提供"院内私有化（OpenAI 兼容）"快捷模板。保存即时热生效（无需重启），并持久化到 .env；
API Key 留空表示不修改原密钥，接口返回一律掩码（sk-***后四位）。
接口：`GET/PUT /api/v1/meta/llm-config`、`POST /api/v1/meta/llm-config/test`
（服务：`app/services/llm_config_service.py`）。

**方式二**：直接改 `.env` 的 `LLM_MODELS`（JSON 数组）并重启：

```json
[{"name":"qwen38","model":"qwen3.8-xxx","base_url":"http://私有化地址/v1","api_key":"***","temperature":0.2}]
```
并把 `LLM_DEFAULT_MODEL=qwen38`，代码与 Prompt 零改动；若 Qwen 提供兼容 embedding 端点，
将 `EMBEDDING_PROVIDER=openai` 并配置 base_url/model/api_key，同时把 Milvus 集合按新维度重建。

> 安全：模型配置写接口无鉴权，当前定位为院内运维界面，生产部署时应置于内网/网关鉴权之后；
> 明文密钥仅存于后端 .env（.gitignore），任何前端接口都不返回明文 key。

## 7. 密钥安全

- 真实密钥仅写入 `backend/.env`（已在 .gitignore），`.env.example` 只放占位符，不进版本库；
- 日志不打印密钥；前端只拿到模型 name/model/base_url，不返回 api_key（`list_available_models`）。

## 8. 降级与容错矩阵

| 依赖异常 | 系统行为 |
|---|---|
| LLM 无 key/调用失败 | 意图走关键词、计划走默认维度、回复走占位模板 |
| Milvus 不可用 | health 标 skipped/error；RAG 返回空，报告继续生成 |
| Embedding 模型异常 | 检索返回空；不影响确定性预检 |
| HIS 缺列/表结构变更 | 正文三级兜底；探活反映在 health |
| Redis 不可用 | 缓存/工作态写失败仅 warning，不阻断对话 |
| ES 不可用 | health 报错（当前主链路不依赖 ES） |
| 报告落库失败 | 异常捕获，对话正常返回 |

## 9. 目录结构

```
multi_medical_agent/
├── backend/
│   ├── app/
│   │   ├── agents/          # 编排器/注册表/record_qc 子图(意图/ReAct/计划/节点/提示词/记忆)
│   │   ├── api/v1/          # FastAPI 路由
│   │   ├── core/            # 配置/日志
│   │   ├── his/             # HIS 只读模型/仓储/归类/预检/bundle
│   │   ├── infra/           # mysql/his/es/redis/milvus 客户端
│   │   ├── llm/             # 模型工厂/本地 embedding
│   │   ├── models/          # 平台库 ORM
│   │   ├── rag/             # 知识库枚举/种子/检索/Milvus 封装
│   │   ├── services/        # 评分/报告/住院聚合
│   │   └── tools/           # function calling 注册中心/HIS 函数
│   ├── scripts/             # init_mysql / ingest_qc_rules
│   └── requirements.txt
├── frontend/src/
│   ├── api/  components/  layouts/  router/  stores/  styles/  views/
├── deploy/milvus/           # Milvus compose
└── docs/                    # 本设计文档集
```

## 10. 已验证的端到端场景

1. RAG 问答：问"抢救记录补记时限"→ 命中 6h 条文（相似度 0.85）→ DeepSeek 引用规范作答；
2. 多轮记忆：连续两轮代词追问，上下文连贯；
3. 住院级质检：绑定孙玉兰 828662002（30 份文书）→ 确定性预检 + 语义检查 → 7000 字 Markdown 报告 + 结构化评分落库；
4. ReAct 自主解析：未绑定住院时给姓名/住院号，模型自行调 search/list 工具确定住院；
5. 知识库管理：语义检索、来源筛选、待核对标记、分页；
6. 六组件健康检查与前端全部页面浏览器实测通过。

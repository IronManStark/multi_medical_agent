# 医疗健康 Multi-Agent 智能体平台

> 从 0 到 1 开发的医疗行业 Multi-Agent 平台。以「平台编排 + Agent 注册」为骨架，
> 已落地 4 个专业 Agent：**病历文书质检、智能问诊、用药咨询、体检报告解读**。
>
> 技术栈：FastAPI + LangGraph/LangChain + SQLAlchemy 2.0(async) + MySQL + Milvus + Redis + Elasticsearch；
> 前端 Vue3 + Vite + Pinia + Element Plus。

---

## 一、项目定位与设计原则

平台最初的目标是开发「病历文书质检 Agent」，但架构上始终按未来 Multi-Agent 平台设计，
不允许写成无法扩展的单体应用。后续三个 Agent 均在同一套注册/编排/记忆/模型工厂机制上增量扩展，
验证了架构的可扩展性。

核心设计原则（贯穿全部 Agent）：

1. **确定性优先**：能用规则/SQL 算清的事实（时限、参考范围、急症红旗、科室路由）一律由确定性代码完成，
   LLM 只做结构化抽取与文案生成，禁止凭记忆编造剂量、禁忌、异常判读。
2. **唯一事实源**：用药咨询只依据 MySQL 回表的说明书原文；体检报告只依据后端真实解析的文本；
   向量检索只负责"定位"，不负责"作答"。
3. **知识库可版本化、可维护、幂等可重跑**：所有入库脚本按业务主键 upsert，重跑不产生重复数据。
4. **模型可配置**：多模型工厂由 `.env` 的 `LLM_MODELS`（JSON 数组）管理，
   切换私有化部署（vLLM/Ollama 等无鉴权端点）只改配置不动代码，前端可视化增删改查与连通性测试。
5. **第三方库只读隔离**：HIS 库与药品库均使用独立只读连接，仅 SELECT，不污染业务库。

---

## 二、目录结构

```text
multi_medical_agent/
├── backend/                          # FastAPI + LangGraph 后端
│   ├── run.sh                        # 启动脚本（uvicorn --reload 热重载）
│   ├── requirements.txt
│   ├── .env                          # 真实连接配置与 LLM_MODELS（不入库）
│   ├── app/
│   │   ├── main.py                   # FastAPI 入口
│   │   ├── core/                     # 配置中心（.env 解析/模型端点）、日志
│   │   ├── infra/                    # 基础设施客户端
│   │   │   ├── mysql.py              #   平台库（medical_agent）
│   │   │   ├── his_mysql.py          #   HIS 只读库（db_emr_zhangzhou）
│   │   │   ├── kb_mysql.py           #   第三方药品只读库（knowledge_search_center_prod）
│   │   │   ├── qc_mysql.py           #   质控引擎规则源库
│   │   │   ├── elasticsearch.py      #   文书正文库
│   │   │   ├── redis.py              #   会话缓存/工作态
│   │   │   └── milvus.py             #   向量库
│   │   ├── models/                   # SQLAlchemy ORM
│   │   │   ├── patient.py            #   患者/住院
│   │   │   ├── medical_document.py   #   文书元数据
│   │   │   ├── chat_session.py       #   会话/消息
│   │   │   ├── regulation.py         #   质控规范条文 + 机器规则
│   │   │   ├── qc_report.py          #   质检报告/缺陷明细
│   │   │   ├── clinical.py           #   智能问诊 5 张 clin_* 表
│   │   │   └── physical_report.py    #   体检报告 + 参考范围表
│   │   ├── agents/                   # Multi-Agent 核心
│   │   │   ├── base.py               #   BaseAgent + AgentDescriptor
│   │   │   ├── registry.py           #   AGENT_REGISTRY 注册中心
│   │   │   ├── orchestrator.py       #   PlatformOrchestrator 平台编排器
│   │   │   ├── memory.py             #   对话历史(MySQL) + 工作态(Redis)
│   │   │   ├── record_qc/            #   病历文书质检 Agent（ReAct/Planning/评分）
│   │   │   ├── consultation/         #   智能问诊 Agent（急症闸门/采集/鉴别分诊）
│   │   │   ├── medication/           #   用药咨询 Agent（意图识别/三路召回/回表作答）
│   │   │   └── physical_report/      #   体检报告解读 Agent（抽取/判读/落库）
│   │   ├── llm/                      # 多模型工厂（ChatOpenAI 兼容）+ 本地 Embedding
│   │   ├── tools/                    # function calling 自定义函数注册中心
│   │   ├── rag/                      # 向量库抽象 + 五个业务集合
│   │   │   ├── vector_store.py       #   Milvus 通用封装
│   │   │   ├── knowledge_base.py     #   质控规范 qc_rules 集合
│   │   │   ├── engine_rule_store.py  #   机器判定规则 qc_engine_rules 集合
│   │   │   ├── medicine_store.py     #   药品 medicine_kb 集合
│   │   │   ├── clinical_store.py     #   疾病/指南 clin_disease_kb、clin_guideline_kb
│   │   │   ├── retriever.py          #   RAG 检索器
│   │   │   └── parse_score_sheet.py  #   浙江2021评分表 Excel 解析
│   │   ├── his/                      # HIS「患者+一次住院」聚合（文书归类/时限预检）
│   │   ├── medicine/                 # 药品说明书：段落映射/三级药名解析/向量同步
│   │   ├── clinical/                 # 问诊知识：红旗匹配/科室路由/模板选择/同步
│   │   ├── physical/                 # 体检参考范围判读（确定性）
│   │   ├── parsers/                  # 报告统一解析层（pdf/docx/xlsx/图片/txt + OCR）
│   │   ├── services/                 # 住院聚合、质检评分、报告服务、LLM 配置服务
│   │   ├── schemas/                  # Pydantic 出入参
│   │   ├── api/v1/                   # REST + SSE 接口
│   │   │   ├── chat.py               #   对话（SSE 流式，15s 心跳保活）
│   │   │   ├── meta.py               #   Agent/模型列表 + LLM 配置管理
│   │   │   ├── health.py             #   基础设施健康检查
│   │   │   ├── his.py                #   住院检索/住院级文书包
│   │   │   ├── knowledge.py          #   规范知识库检索
│   │   │   ├── engine_rules.py       #   机器规则查询/统计/检索
│   │   │   ├── medicine_kb.py        #   药品库同步状态/触发
│   │   │   ├── consult_kb.py         #   问诊知识库状态/疾病同步/规则重载
│   │   │   ├── physical_reports.py   #   体检报告上传/详情
│   │   │   └── reports.py            #   质检报告台账
│   │   └── uploads/                  # 体检报告上传落盘（不入库）
│   └── scripts/                      # 幂等运维脚本（见「脚本清单」）
├── frontend/                         # Vue3 + Vite + Element Plus + Pinia
│   └── src/
│       ├── views/                    # 对话工作台 / 知识库 / 质检台账 / 健康状态
│       ├── components/               # 住院选择器、报告上传、消息气泡、模型切换等
│       ├── stores/                   # Pinia（chat 等）
│       ├── api/                      # axios 封装（platform.ts / http.ts）
│       ├── router/  layouts/  styles/  utils/
├── docs/                             # 13 篇设计文档 + 指南导入目录（见「文档索引」）
└── deploy/milvus/                    # Milvus 部署文件（复用虚拟机 MinIO）
```

---

## 三、功能模块描述

### 3.1 平台层（所有 Agent 共享）

| 模块 | 能力 |
| --- | --- |
| Agent 注册中心 | `BaseAgent` + `AgentDescriptor` 声明式注册，新 Agent 只需实现 `build_graph()` 并注册 |
| 平台编排器 | `PlatformOrchestrator` 统一路由：意图路由 → 注入近 8 轮对话记忆 → 执行 Agent 子图 → 回传结构化产物 → 写 Redis 工作态 |
| 对话通道 | SSE 流式输出（token/done/error 事件，15s 心跳保活），前端 Markdown 渲染 |
| 多模型工厂 | `.env` `LLM_MODELS` 多端点管理；前端可视化配置（增删改查/默认模型/连通性测试），变更后列表自动刷新 |
| 记忆机制 | MySQL 对话历史（近 8 轮注入）+ Redis 工作态（visit_no / 报告 ID / 问诊档案跨轮沿用） |
| Embedding | 本地 `BAAI/bge-small-zh-v1.5`（512 维，COSINE，离线模式防联网卡死），无 API 成本 |
| function calling | `tools/registry.py` 自定义函数注册中心，按任务类型挂载给各 Agent |

### 3.2 病历文书质检 Agent（record_qc）

以「患者 + 一次住院」为质检对象，确定性聚合该次住院全部文书（不用向量召回文书，避免漏检）。

- **数据接入**：HIS 只读库 `db_emr_zhangzhou`（住院/617 万份文书元数据/正文三级兜底）；
  30 份文书归类、15 份核心正文按优先级装配（单份 3000 字、总量 24000 字上限）。
- **确定性预检**：入院记录 24h、首次病程 8h、主治查房 48h、出院记录 24h、抢救记录 6h 提示、
  核心文书缺失/暂存——时间事实由系统计算，LLM 不做时间算术。
- **ReAct**：LLM function calling 自主调用 4 个 HIS 函数（思考→行动→观测，4 步上限，已绑定住院确定性短路）。
- **Planning**：按病例标签/文书构成动态生成质检维度计划（输血/会诊等个性化维度）。
- **规则知识库**：四类规范版本化入库（书写规范/国家电子病历规范/浙江省 2021 评分表 141 条官方细则 23 项单项否决/院内规则），
  MySQL 存元数据、Milvus `qc_rules` 存向量；机器判定规则独立存 `qc_engine_rules` 集合，不混合。
- **评分引擎**：官方浙江 2021 口径（≥90 甲 / 80~89.9 乙 / <80 或否决成立丙）；单项否决扣 10 不累积、重复不重扣；
  防误判闸门——签名类否决转人工核对、证据不足否决自动降级。
- **产物**：结构化报告（评分卡前置 + 缺陷明细）落 `qc_report/qc_report_finding` 双表，前端台账页列表/抽屉详情。

### 3.3 智能问诊 Agent（consultation）

定位门诊诊前：急症拦截 → 病史采集 → 鉴别方向 → 预检分诊；不开处方、不下确诊。

- **急症安全闸门（确定性优先）**：红旗规则「组内 AND(空格)、组间 OR(|)」匹配先于 LLM 执行；
  A 级零延迟短路且不做否定词排除（宁枉勿纵），B 级过滤「没/无/未/否认」近邻修饰避免误报；LLM 辅判兜底。
- **多轮病史采集**：LLM 只输出增量补丁，合并到 Redis 跨轮档案（consult_profile）；每轮最多 2 问、最多 3 轮；
  结构化后的阴性症状（negatives）排除出红旗扫描文本，防止「阴性症状：便血」丢失否定语境误报。
- **鉴别分诊**：疾病向量（`clin_disease_kb`，一病一向量）+ 指南向量（`clin_guideline_kb`，文档块）双路 RAG，
  叠加症状→科室确定性路由。
- **诊疗知识库**：平台库 5 张 `clin_*` 表（科室/红旗/症状路由/问诊模板/疾病）+ 种子数据 + 前端维护入口，
  数据扩充留给医务人员。

### 3.4 用药咨询 Agent（medication_advisor）

数据源为第三方只读库 `knowledge_search_center_prod.kg_medicine_detail`（约 3.1 万实体，仅 5266 个有说明书正文）。

- **意图识别**：LLM 结构化输出识别「某药怎么用」（medicine_usage）/「某药详情」（medicine_detail）/
  「什么病用什么药」（disease_medicine）三类意图，支持多轮指代消解；LLM 不可用时关键词规则兜底。
- **药名解析**：通用名精确 → 商品名整词 → 包含匹配三级解析；类目骨架节点（无正文）不向量化、
  检索时 EXISTS 正文过滤；用户只说成分名时自动降级到同成分有正文品规并提示核对药名。
- **疾病问药**：疾病原名/治疗用药/适应症三路向量召回，按最高分融合，提升候选对症率。
- **作答约束**：向量只负责"找到是哪个药"，回答只依据 MySQL 回表的说明书原文（段落映射 33 段、焦点段落裁剪），
  禁止 LLM 凭记忆编造剂量/禁忌。
- **向量同步**：药品向量独立存 Milvus `medicine_kb`（一药一向量，主键 entity_id 幂等 upsert），前端可触发重建。

### 3.5 体检报告解读 Agent（physical_report）

支持上传 **PDF、图片、Word(docx)、Excel(xlsx)、txt** 等格式的体检报告。

- **统一解析层**（`parsers/report_parser.py`）：PDF 三级解析——pypdf 抽取 → 可读字符质量门控（占比≥0.9）→
  PyMuPDF 复抽 → 渲染 OCR；图片/扫描件用 rapidocr-onnxruntime（纯 pip CPU、模型内置、按 y 坐标排序还原版式）；
  后端真实抽取文本为唯一事实源，无示例内容兜底。
- **指标抽取**：LLM 只誊抄指标（名称/数值/单位/报告自带参考范围），150s `asyncio.wait_for` 硬墙，
  外部模型挂起时降级确定性小结。
- **确定性判读**（`physical/reference.py`）：报告自带范围优先 → `lab_reference` 参考范围表（性别分行取并集）→
  定性判读（阴性/阳性/+-）→ 箭头兜底；状态 high/low/normal/abnormal/unknown，LLM 不得自判异常。
- **前端展示**：上传组件（进度条 + 解析元信息）、解读面板（异常标签 + 全部指标表格）、多轮追问跨轮沿用报告上下文。

---

## 四、开发思路与步骤

整体开发遵循「先搭平台骨架 → 再做深单个 Agent → 然后横向复制扩展」的节奏，
每个 Agent 都按「概要设计 → 开发任务拆解 → 编码 → 真实数据联调 → 运维方案」推进。

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| 第一步 | 环境与框架搭建：venv/依赖、四库联通（MySQL/ES/Redis/Milvus）、Agent 注册中心 + 编排器 + SSE 对话通道、模型工厂 | 已完成 |
| 第二步 | 质控规范知识库与 RAG：四类规范版本化入库（MySQL 元数据 + Milvus 向量）、幂等入库脚本、知识库页面语义检索 | 已完成 |
| 第三步 | HIS 真实数据接入与住院级质检：只读库三级兜底、「患者+一次住院」聚合、确定性时限预检、HIS function calling、住院检索选择器 | 已完成 |
| 第四步 | 质检 Agent 能力增强：对话记忆、ReAct、Planning、结构化报告双表落库、质检台账页 | 已完成 |
| 第五步 | 官方浙江 2021 评分表导入：Excel 解析 141 条细则 + 23 项否决、评分引擎切官方口径、防误判闸门 | 已完成 |
| 第六步 | 质控引擎机器规则：`qc_engine_rules` 独立集合、规则统计/检索面板 | 已完成 |
| 第七步 | 模型配置管理：`.env` 多模型工厂 + 前端可视化配置/连通性测试/对话工作台模型切换 | 已完成 |
| 第八步 | 用药咨询 Agent：意图识别 → 三级药名解析 → 向量定位 → MySQL 回表作答（实现见 `app/medicine` 与 `app/agents/medication`） | 已完成 |
| 第九步 | 智能问诊 Agent：概要设计（docs/12）→ 任务拆解 → 全链路开发 → 5 类场景验证；诊疗知识库只搭骨架并给出维护方案 | 已完成 |
| 第十步 | 体检报告解读 Agent：统一文件解析层（PDF/图片 OCR/Office）→ 参考范围种子 → 判读引擎 → 上传/解读/追问全链路 | 已完成 |

开发中的关键决策与踩坑（已固化为工程约束）：

- **骨架数据污染**：药品库 2.6 万类目骨架节点无正文，首次全量向量化导致疾病问药召回全空——
  改为仅有正文实体向量化 + 检索 EXISTS 过滤 + 成分名降级重解析。
- **否定语境误报**：「没便血」误触发红旗——双层防线：原始文本近邻否定字符窗口（B 级）+
  LLM 结构化 negatives 排除出扫描文本。
- **PDF 乱码入库**：CJK CID 字体 PDF 抽取乱码——文本质量门控，不合格走复抽/OCR。
- **外部模型挂起**：LLM 调用加 150s 硬墙，超时降级确定性输出；SSE 心跳保活防代理断连。
- **LangGraph TypedDict**：节点 return 的透传字段必须先在 state 声明，否则被静默过滤。
- **sentence-transformers 联网检查**：强制本地缓存 + 离线模式，避免后端启动卡死。
- **Milvus 计数滞后**：upsert/delete 后需 `flush()` 才能读到准确实体数。

---

## 五、开发内容清单

### 5.1 基础设施与数据

| 组件 | 用途 | 说明 |
| --- | --- | --- |
| MySQL（平台库 medical_agent） | 会话/规范条文/机器规则/质检报告/问诊 5 表/体检报告/参考范围 | `scripts/init_mysql.py` 建表 |
| MySQL（HIS 只读 db_emr_zhangzhou） | 住院/文书元数据/文书正文 | 独立 engine，仅 SELECT |
| MySQL（药品只读 knowledge_search_center_prod） | `kg_medicine_detail` 说明书库 | 独立 engine，仅 SELECT |
| Elasticsearch 8.5 | 文书正文全文索引 | 超大病历按需调取 |
| Redis | 会话缓存、工作态、问诊跨轮档案 | |
| Milvus 2.6 | 5 个业务集合：`qc_rules` / `qc_engine_rules` / `medicine_kb` / `clin_disease_kb` / `clin_guideline_kb` | 物理隔离、幂等 upsert |
| LLM | OpenAI 兼容协议多端点（开发期 DeepSeek，可切私有化） | `.env` `LLM_MODELS` |
| Embedding | 本地 BAAI/bge-small-zh-v1.5 | 512 维，hf-mirror 离线 |

### 5.2 脚本清单（backend/scripts/，均幂等可重跑）

| 脚本 | 作用 |
| --- | --- |
| `init_mysql.py` | 平台库建表（结构变更时执行） |
| `ingest_qc_rules.py` | 四类质控规范条文入库 + 向量化 |
| `import_zhejiang_2021.py` | 官方浙江 2021 评分表 141 条 + 23 项否决导入 |
| `import_engine_rules.py` | 质控引擎机器规则导入 `qc_engine_rules` |
| `sync_medicine_kb.py` | 药品说明书向量重建（跳过骨架、删除历史骨架向量） |
| `seed_clinical_kb.py` | 问诊知识种子（10 科室/12 红旗/15 路由/22 模板字段/8 疾病） |
| `sync_clinical_disease.py` | 疾病向量同步 `clin_disease_kb` |
| `ingest_clinical_guidelines.py` | 指南文档（docs/clinical_guidelines/）切块入 `clin_guideline_kb` |
| `seed_lab_reference.py` | 体检参考范围种子（40 条：血常规/肝肾/糖脂/尿/甲功/肿瘤标志物） |

### 5.3 前端页面

| 页面 | 功能 |
| --- | --- |
| 对话工作台 | Agent 侧边栏切换、住院检索绑定、体检报告上传、模型切换（限配置列表内）、SSE 流式渲染、急症告警/建议标签/病史折叠/指标表格等 Agent 专属展示 |
| 质控规范知识库 | 条文按来源筛选/分页/待核对标记 + 自然语言语义检索 |
| 质检报告台账 | 报告列表、评分卡、缺陷明细抽屉 |
| 基础设施状态 | MySQL/ES/Redis/Milvus/LLM/Embedding 健康卡片（含实时数据量） |

---

## 六、启动与运维

```bash
# 1. 后端（首次自动建 venv 并装依赖；--reload 热重载，改 .py 保存即生效）
bash ./backend/run.sh
#   接口文档：http://127.0.0.1:8000/docs
#   健康检查：http://127.0.0.1:8000/api/v1/health

# 2. 前端
cd frontend && npm install && npm run dev     # http://localhost:5173

# 3. 手动重启后端（热重载未生效时）
lsof -ti tcp:8000 | xargs kill -9 && cd backend && bash run.sh

# 4. 数据库结构变更
cd backend && ./.venv/bin/python scripts/init_mysql.py
```

运维注意：

- `.env`、`requirements.txt` 变更不会被热重载捕获，需手动重启；
- 上传目录 `backend/app/uploads/` 不入库；
- 模型配置在前端「LLM 配置」对话框修改后立即生效（模型列表自动刷新）。

---

## 七、文档索引（docs/）

| 文档 | 主题 |
| --- | --- |
| 01 ~ 10 | 系统架构、Agent 编排、ReAct 与 function calling、意图与 Planning、RAG、记忆与上下文、Prompt 设计、数据与存储、质检评分与报告、部署与 API |
| 11-rule-vectorization-guide.md | 规则向量化运维指南 |
| 12-smart-consultation-design.md | 智能问诊概要设计 + 开发任务拆解 + 知识库维护方案 |
| 13-physical-report-guide.md | 体检报告解读设计与运维说明 |
| clinical_guidelines/ | 诊疗指南文档目录（导入规范见其 README） |

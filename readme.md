# 医疗健康 Multi-Agent 智能体平台

## 第一阶段

你是一名资深的 AI Agent 架构师、医疗大模型应用架构师、RAG 专家、Multi-Agent 系统架构师，同时具有医院 HIS/EMR/LIS/PACS、电子病历质控、医疗数据治理和医疗信息化项目开发经验。
现在请协助我从 0 到 1 开发一个“医疗健康 Multi-Agent 智能体平台”。
平台未来包含 4 个专业 Agent：
1.病历文书质检 Agent

2.智能问诊 Agent

3.用药咨询 Agent

4.体检报告解读 Agent

当前只开发第 1 个 Agent：

【病历文书质检 Agent】

但整个系统必须按照未来 Multi-Agent 平台进行架构设计，不能把病历质检写成一个无法扩展的单体应用。

病历文书质检 Agent 必须实现两个核心能力：

[目标 1：

按照以下规范进行病历质量检查：

《病历书写基本规范》

浙江省住院病历质量检查评分表

国家相关电子病历管理规范

医院内部病历质控规则

规范必须设计成可版本化、可维护、可扩展的知识库。

目标 2：

必须以“患者 + 一次住院”为核心质检对象。

不能只对单份病历进行独立检查。

系统必须能够获取一个患者本次住院期间的全部医疗文书和相关临床数据]

开发基础环境：

[服务器使用我本地的虚拟机环境：10.211.55.4  用户密码：root/Cdb930823
mysql：10.211.55.4:3306  root/Cdb930823
es:10.211.55.4:9200 elastic/Cdb930823!
redis:10.211.55.4:6379 密码：mkb@redis.prd]

开发的agent是网页版，符合当前大部分harness等页面形式，前端使用vue3开发，后端使用fastapi框架开发，且可有配置使用的模型，使用langGraph/langchain框架开发，质控规则库使用向量数据库使用milvus。患者数据和文书键值等使用mysql数据库，文书详情内容使用es数据库，会话缓存使用redis数据库

agent需要包含编排功能，能够根据用户输入，自动调用不同的模型，完成任务。
需要能function calling 调用不同的函数，完成任务。
函数的定义和实现，需要根据任务的类型和需求，进行自定义。
有rag功能，能够根据用户输入，自动从知识库中检索相关知识，辅助完成任务。

---

## 第一步：开发环境与框架搭建（已完成）

### 目录结构

```
multi_medical_agent/
├── backend/                # FastAPI + LangGraph 后端
│   ├── app/
│   │   ├── core/           # 配置中心(.env)、日志
│   │   ├── infra/          # MySQL / Elasticsearch / Redis / Milvus 客户端
│   │   ├── models/         # SQLAlchemy ORM（患者/住院/文书/会话）
│   │   ├── agents/         # Multi-Agent 注册中心 + 平台编排器(LangGraph)
│   │   │   └── record_qc/  # 病历文书质检 Agent 子图
│   │   ├── llm/            # 多模型工厂（OpenAI 兼容，可配多个模型）
│   │   ├── tools/          # function calling 自定义函数注册中心
│   │   ├── rag/            # 规范知识库版本抽象 + Milvus 向量检索
│   │   ├── services/       # “患者+一次住院”数据聚合（MySQL+ES）
│   │   └── api/v1/         # health / meta / chat(SSE) 接口
│   ├── scripts/init_mysql.py
│   └── .env                # 真实连接配置（不入库）
├── frontend/               # Vue3 + Vite + Element Plus + Pinia
│   └── src/（对话工作台 / 基础设施状态页）
└── deploy/milvus/          # Milvus 部署文件（暂缓，虚拟机加内存后使用）
```

### 启动方式

```bash
# 1. 后端（首次会自动建 venv 并装依赖）
cd backend && ./run.sh
#   接口文档：http://127.0.0.1:8000/docs
#   健康检查：http://127.0.0.1:8000/api/v1/health

# 2. 前端
cd frontend && npm install && npm run dev
#   http://localhost:5173

# 3. 初始化数据库（结构变更时执行）
cd backend && ./.venv/bin/python scripts/init_mysql.py
```

### 当前联通状态

| 组件 | 状态 | 说明 |
|---|---|---|
| MySQL 8.0.39 | 正常 | medical_agent 库，6 张表（含 qc_regulation_rule 规范条文库） |
| Elasticsearch 8.5.1 | 正常 | 文书正文库 |
| Redis | 正常 | 会话缓存 |
| Milvus 2.6.25 | 正常 | 虚拟机 10.211.55.4，etcd+milvus 复用现有 MinIO（bucket: milvus-medical，rocksmq 模式） |
| LLM | 正常 | 开发期 DeepSeek（deepseek-chat / deepseek-reasoner）；上线改 .env 的 LLM_MODELS 为私有化 Qwen3.8 即可 |
| Embedding | 正常 | 本地 BAAI/bge-small-zh-v1.5（512 维，无需 API）；模型走 hf-mirror，已禁用 hf-xet |

### 第二步：质控规范知识库与 RAG（已完成）

- 四类规范已版本化入库：《病历书写基本规范》12 条（2010 版真实条文）、国家电子病历规范 3 条（2017 试行）、
  浙江省评分表 4 条 / 院内规则 2 条（**模板条文，带"待核对"标记，需用官方评分表与院内制度替换**），共 21 条；
  MySQL 存元数据（来源/版本/章节/等级/扣分维度），Milvus 存向量。
- 入库脚本（幂等，可重跑）：`backend/.venv/bin/python scripts/ingest_qc_rules.py`
- 前端新增"质控规范知识库"页：自然语言语义检索（相似度展示）+ 条文按来源筛选/分页/待核对标记。
- 病历质检 Agent 的 RAG 节点已真实生效：提问 → bge 向量化 → Milvus 召回 → DeepSeek 基于条文作答（实测
  "抢救记录补记时限"top1 条文相似度 0.85，回答准确引用规范名称与条款）。

### 第三步：HIS 真实住院数据接入与住院级质检（已完成）

- HIS 只读库接入：`db_emr_zhangzhou`（同 MySQL 实例独立 schema，独立 engine，只读不写）。
  - `emr_patient_basic_info`：一行=一次住院（visit_no 为核心键）；
  - `emr_blws_med_record`：617 万份文书元数据（case_time 医生填写时间为时限依据）；
  - `emr_blws_med_record_data`：文书纯文本正文（该表由 HIS ETL 维护，结构可能变更，
    代码已做"data 表 content → 主表 content/original_content"三级兜底）。
- "患者+一次住院"聚合（app/his/）：检索住院 → 30 份文书归类（医生核心文书/护理告知类）
  → 15 份核心正文按优先级装配（每份 3000 字、总量 24000 字上限）。
- 确定性预检（系统算事实，LLM 不做时间算术）：入院记录 24h、首次病程 8h、主治查房 48h、
  出院记录 24h、抢救记录 6h 人工核对提示、核心文书缺失/暂存；
  已识别该 HIS 的 sign_date/sign_physicians 全库为空（签名在其他系统），不做签名判空避免误报。
- function calling 新增 4 个 HIS 函数：search_his_admission / fetch_admission_overview /
  list_admission_documents / get_document_content。
- 前端对话页新增住院检索选择器（住院号/病案号/姓名，防抖远程搜索、绑定/解绑），
  助手回复支持 Markdown 渲染（marked + DOMPurify）；健康页新增 HIS 卡片（实时 COUNT 住院量）。
- 实测（住院号 828662002 孙玉兰，30 份文书）：DeepSeek 输出 7000+ 字结构化质检报告，
  系统预检 0 项时限问题，语义层发现输血同意书患方签名缺失、血型信息矛盾、
  入出院诊断演变链断裂、护士签在"配偶"栏、先治疗后签字等真实缺陷，评定乙级风险并列待核事项。

### 第四步：Agent 能力增强与结构化报告（已完成）

- 上下文记忆：MySQL 近 8 轮对话历史注入（多轮代词追问实测贯通）+ Redis 工作态（visit_no/scope）；
- ReAct：LLM function calling 自主调 HIS 函数（思考→行动→观测循环，4 步上限，已绑定住院确定性短路）；
- Planning：按病例标签/文书构成动态生成质检维度计划（输血/会诊等个性化维度，含默认降级）；
- 结构化报告：JSON 模式抽取语义问题 + 确定性预检合并评分（A10/B5/C2 参考扣分，甲/乙/丙评级），
  qc_report/qc_report_finding 双表落库；前端"质检报告台账"页支持列表/抽屉详情/缺陷台账；
- 完整设计文档见 [docs/](./docs/README.md)（架构图、Agent 编排、ReAct、RAG、意图、Planning、记忆、Prompt、评分等）。

### 第五步：官方浙江2021评分表导入与正式评分（已完成）

- 解析官方《浙江省住院病历质量检查评分表（2021版）》Excel：10 章节、141 条评分细则、23 项单项否决
  （`app/rag/parse_score_sheet.py`），幂等导入脚本 `scripts/import_zhejiang_2021.py`；
- 141 条官方条文（含真实扣分值 0.5~10、否决标记 is_veto）入 MySQL + Milvus，
  早期 4 条"待核对"模板自动停用并删除向量；规则码 ZJ2021-{章节}-R{Excel行号} 可溯源；
- 评分引擎切换官方口径：≥90 甲级 / 80~89.9 乙级 / <80 或否决成立丙级；单项否决扣 10 不累积、重复项不重扣；
- RAG 多路召回（16 条候选）保证"问题→官方条文"匹配覆盖；LLM 抽取强制回填规则码（实测 100% 命中）；
- 防误判闸门：签名类否决自动转人工核对、"可能/雷同"等证据不足否决自动降级；评分卡前置进报告正文；
- 实测孙玉兰病例：95 分甲级（R42 扣2 + R131/R57/R125 各扣1），模型误判的 3 项否决被闸门正确拦截。

### 后续步骤预告

第六步：缺陷整改状态闭环（待整改/复核/销项）、质控统计看板（科室/医生/缺陷类型）、
院内制度规则库替换；
第七步：Elasticsearch 文书全文索引支撑超大病历按需调取，扩展检验检查/医嘱数据域与长期记忆（跨住院画像）。

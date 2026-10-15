# 医疗健康 Multi-Agent 智能体平台 · 设计文档

> 项目：医疗健康综合智能体平台（Multi-Agent + RAG + LangGraph + LangChain）
> 版本：v0.3（HIS 真实数据接入 + 住院级质检 + 结构化报告）
> 文档说明：本套文档全部基于仓库真实代码撰写，每个模块均给出对应代码路径作为证据锚点；图使用 Mermaid，可在支持 Mermaid 的 Markdown 阅读器中直接渲染。

## 一、文档导航

| 编号 | 文档 | 内容 |
|---|---|---|
| 01 | [系统总体架构](./01-system-architecture.md) | 分层架构、技术栈、部署拓扑、一次质检请求的完整生命周期 |
| 02 | [Agent 编排设计](./02-agent-orchestration.md) | Multi-Agent 注册表、平台编排器、LangGraph 状态图、状态通道 |
| 03 | [ReAct 与 Function Calling](./03-react-and-function-calling.md) | ReAct 思考-行动-观测循环、工具注册中心、HIS 函数、轨迹与步数控制 |
| 04 | [意图识别与 Planning](./04-intent-and-planning.md) | 意图分类、降级策略、动态质检计划生成 |
| 05 | [RAG 知识库设计](./05-rag-design.md) | 规范版本化、双库存储、bge 向量、Milvus 集合、检索与入库管线 |
| 06 | [上下文记忆设计](./06-memory-and-context.md) | 短期对话记忆、Redis 工作态、住院 bundle 上下文窗口管理 |
| 07 | [Prompt 设计](./07-prompt-design.md) | 全部提示词清单、设计原则、口径约束、降级与防幻觉 |
| 08 | [数据与存储设计](./08-data-and-storage.md) | 平台库/HIS 只读库/ES/Redis/Milvus 表结构与职责边界 |
| 09 | [质检评分与报告设计](./09-qc-scoring-and-report.md) | 确定性预检、评分引擎、甲乙丙评级、结构化报告与缺陷台账 |
| 10 | [API 与部署运维](./10-deployment-and-api.md) | HTTP/SSE 接口清单、错误处理、部署方式、密钥与模型切换 |
| 11 | [质控规则向量化方法手册](./11-rule-vectorization-guide.md) | qc_rule 机器规则向量化 Milvus 的标准流程、schema、文本构造、幂等更新 |

## 二、系统能力速览

- **多 Agent 架构**：平台编排器按意图路由到专业 Agent；当前上线「病历文书质检 Agent」，预留智能问诊/用药咨询/体检解读 3 个槽位。
- **住院级质检**：以"患者 + 一次住院（visit_no）"为边界，聚合该次住院全部医疗文书（HIS 617 万份文书库）做整体检查，而非单文书检查。
- **RAG 规范库**：四类规范版本化（病历书写基本规范 / 浙江省评分表 / 国家电子病历规范 / 院内规则），Milvus 向量检索 + bge 中文向量。
- **确定性 + 语义双层检查**：系统用代码算时限/缺失等事实（24h/8h/48h/6h），LLM 做一致性、知情同意、诊疗闭环等语义检查。
- **结构化产出**：Markdown 质检报告 + 评分评级（甲/乙/丙）+ 缺陷台账，全部持久化可归档。
- **双模型配置**：开发期 DeepSeek（OpenAI 兼容协议），上线改环境变量即可切换私有化 Qwen3.8。

## 三、技术栈

| 层 | 技术 |
|---|---|
| 前端 | Vue 3 + TypeScript + Vite + Element Plus + Pinia |
| 后端 | Python 3.11 + FastAPI + LangChain 1.x + LangGraph 1.x |
| 大模型 | DeepSeek（deepseek-chat / deepseek-reasoner），OpenAI 兼容协议 |
| Embedding | 本地 BAAI/bge-small-zh-v1.5（512 维，sentence-transformers + CPU） |
| 向量库 | Milvus 2.6.25 Standalone（rocksmq + etcd + MinIO） |
| 业务库/His | MySQL 8.0（medical_agent 业务库 + db_emr_zhangzhou HIS 只读库） |
| 缓存 | Redis 7 |
| 文书全文 | Elasticsearch 8.5.1（预留，当前正文取自 HIS） |

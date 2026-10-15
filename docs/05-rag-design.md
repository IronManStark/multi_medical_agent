# 05 · RAG 知识库设计

## 1. 设计目标

病历质检的结论必须有据可依，且规范会持续修订。RAG 层实现：
1. 四类质控规范**版本化**存储，可维护、可回溯；
2. 用户问题/病历内容 → 向量召回最相关条文，注入生成提示词；
3. 向量库异常时自动降级（返回空，不让主链路崩溃）。

## 2. 双库分工（元数据与向量分离）

```mermaid
flowchart LR
    ADMIN[规范维护/入库脚本] --> MySQL[("MySQL<br/>qc_regulation_rule<br/>元数据/版本/分值/生效状态")]
    ADMIN --> EMB[bge-small-zh 向量化]
    EMB --> MIL[("Milvus<br/>qc_rules<br/>向量+来源+版本+正文")]
    Q[用户问题] --> EMB2[bge 向量化]
    EMB2 --> SEARCH[Milvus COSINE TopK]
    SEARCH --> CTX[注入 LLM 提示词]
    MySQL -.版本/分值/审计.- CTX
```

- **MySQL `qc_regulation_rule`**（代码：`app/models/regulation.py`）：条文编码、来源、版本、章节、严重等级、扣分值、质检维度、是否生效、是否已向量化、`need_confirm` 待核对标记；唯一键 `(rule_code, version)`；
- **Milvus `qc_rules`**（代码：`app/rag/vector_store.py`）：rule_id、source、version、title、content + 512 维向量，只存检索所需字段；
- 职责分离：关系库负责"管理与审计"，向量库负责"相似度召回"。

## 3. 四类规范与版本口径

代码：`app/rag/knowledge_base.py`（`RegulationSource` 枚举 + `SOURCE_LABELS`）

| source | 名称 | 当前版本 | 条目 | 口径 |
|---|---|---|---|---|
| writing_basic | 《病历书写基本规范》 | 2010（卫医政发〔2010〕11号） | 12 | 公开真实条文（24h/8h/48h/6h 等） |
| national_emr | 《电子病历应用管理规范（试行）》 | 2017试行（国卫办医发〔2017〕8号） | 3 | 公开真实条文 |
| zhejiang_score | 浙江省住院病历质量检查评分表 | **2021 官方版** | **141** | 官方 Excel 解析导入，含真实分值与否决标记（23 项单项否决） |
| hospital_internal | 医院内部质控规则 | 院内模板v1 | 2 | 模板，由质控科替换 |

> 浙江2021条文由官方 Excel 经 `app/rag/parse_score_sheet.py` 解析、
> `scripts/import_zhejiang_2021.py` 幂等入库；规则码 `ZJ2021-{章节}-R{行号}` 可溯源到表格行；
> 早期的 4 条"待核对"模板条文已停用（active=0）并从 Milvus 删除向量。
> 解析器按 B/C/D/E 列结构提取"章节→项目→评分细则"，自动识别"单项否决"与扣分值（范围取上限）。

## 4. Embedding 方案

代码：`app/llm/embedder.py`

| 项 | 选择 | 原因 |
|---|---|---|
| 模型 | BAAI/bge-small-zh-v1.5 | 中文医疗文本效果好、512 维、CPU 可跑（约 100MB） |
| 部署 | 本地 sentence-transformers | DeepSeek 无 embedding 接口；数据不出院、零调用成本 |
| 归一化 | normalize_embeddings=True | 与 Milvus COSINE 度量口径一致 |
| 并发 | asyncio.to_thread 包装同步推理 | 不阻塞 FastAPI 事件循环，单例懒加载 |
| 下载 | HF_ENDPOINT=hf-mirror.com；HF_HUB_DISABLE_XET=1 | 国内镜像；禁用 hf-xet 避免镜像兼容假死 |
| 切换 | EMBEDDING_PROVIDER=openai | 私有化 Qwen 若提供 embedding 端点，改配置即切 |

## 5. Milvus 集合结构

| 字段 | 类型 | 说明 |
|---|---|---|
| rule_id | VARCHAR(128) PK | `{source}:{rule_code}:{version}`，跨版本幂等 |
| embedding | FLOAT_VECTOR(512) | COSINE + AUTOINDEX |
| source / version | VARCHAR | 过滤与展示 |
| title / content | VARCHAR(65535) | 条文标题与正文 |

- 维度由配置 `MILVUS_VECTOR_DIM=512` 统一管理，与 bge 模型严格对齐（换模型必须重建集合）；
- 部署：Milvus 2.6 Standalone，显式 `MQ_TYPE=rocksmq`，etcd + 复用既有 MinIO（bucket `milvus-medical`）。

## 6. 检索链路

代码：`app/rag/retriever.py::QcRuleRetriever.retrieve(query, top_k=5)`

```mermaid
flowchart TD
    A[query] --> B{embedding 就绪?}
    B -->|否| Z[返回空列表 降级]
    B -->|是| C[bge 生成 query 向量]
    C --> D{向量化成功?}
    D -->|否| Z
    D -->|是| E[Milvus search COSINE top_k]
    E --> F{检索成功?}
    F -->|否| Z
    F -->|是| G[返回 hits: rule_id/source/version/title/content/score]
```

- 分数语义：COSINE 相似度（bge 已归一化），越接近 1 越相关（实测"抢救记录多长时间内补记"top1=0.85 命中 6 小时条文）；
- 检索结果在两处使用：
  1. API `/api/v1/knowledge/search`（知识库页语义检索）；
  2. 质检图 `retrieve_regulations` 节点，Top6 注入报告生成提示词。

## 7. 入库管线（幂等）

代码：`scripts/ingest_qc_rules.py`、种子数据 `app/rag/seed_rules.py`

```mermaid
flowchart LR
    A[SEED_RULES] --> B{MySQL 存在<br/>rule_code+version?}
    B -->|否| C[插入元数据 embedded=0]
    B -->|是且未向量化| D[加入待嵌入队列]
    C --> D
    D --> E[bge 批量向量化]
    E --> F[Milvus upsert by rule_id]
    F --> G[回写 embedded=true]
```

- **幂等**：条文按唯一键去重，向量按主键 upsert，可随时修改种子后重跑；
- 向量化文本 = `标题。正文`，让短标题与长条文都参与语义匹配；
- 未来维护方式：医院提供官方评分表后，新增新版本条目（version 递增），把旧版本 `active=false`，检索可按版本灰度。

## 8. 降级与边界

| 风险 | 处理 |
|---|---|
| Milvus 未启用/不可达 | `connect_milvus()` 返回 False，检索返回空，生成提示词中条文段为空并提示模型谨慎作答 |
| 首次模型下载慢/失败 | 模型本地缓存；下载走镜像；禁用 xet；失败只影响检索不影响确定性预检 |
| 条文不足/模板分值缺失 | 模型被明确告知"模板条文不得作为扣分值依据，以官方版本为准" |
| 检索到不相关条文 | TopK 截断 + 来源/标题/版本完整呈现，模型自行取舍 |

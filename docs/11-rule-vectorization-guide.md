# 11 · 质控规则向量化方法手册

> 适用：把外部质控规则库向量化到 Milvus 的完整方法。本文以 `db_quality_ctrl_test.qc_rule`（2059 条预置机器规则）导入 `qc_engine_rules` 集合为实例，沉淀可复用的标准流程。

## 1. 两类规则，两个集合（先分清再动手）

系统中"规则"有两种本质不同的形态，分别存不同 Milvus 集合：

| 维度 | 规范条文（人工） | 机器规则（引擎） |
|---|---|---|
| 集合名 | `qc_rules` | `qc_engine_rules` |
| 来源库 | medical_agent.qc_regulation_rule / Excel 导入 | db_quality_ctrl_test.qc_rule |
| 形态 | 自然语言条款（"应当在8小时内完成"） | 结构化判定逻辑（【前提条件】+【命中条件】） |
| 用途 | 给 LLM 当**引用依据** | 按语义**召回适用的判定规则/规则编码**，未来驱动确定性引擎 |
| 条数 | 158（浙江141+国家规范17） | 2059 |
| 主键 | rule_id=`{source}:{code}:{version}` | rule_code（如 ZZJC_001、BZBW_005） |

**不要混存**：两者字段结构不同（机器规则有 rule_type/negative/分值等执行属性），检索场景不同，混在一起会互相稀释召回结果。

## 2. 源表分析（导入前必做）

导入前用 information_schema 核实（禁止凭表名/印象写字段）：

```bash
cd backend && .venv/bin/python - <<'EOF'
# 列结构、枚举分布、空值率、样本，四件事查清楚再写映射
EOF
```

qc_rule 关键事实（实测）：

| 项 | 值 |
|---|---|
| 总行数 | 2059（rule_code 唯一、rule_name/hit_desc 100% 非空） |
| rule_type | 1合规774 / 2及时110 / 3完整837 / 4相似23 / 5一致219 / 0其他88 / -1自定义8 |
| negative（单项否决） | 1 的 8 条 |
| category | 1住院1961 / 2门诊98 |
| use_case | 1环节15 / 2终末0 / 3所有2043 |
| version | 1.0 为主 |
| doc_type | 数字编码（36病案首页/1入院记录/3病程…），语义在 rule_name 与 qc_scope 表 |
| expand_content | 99% 为空（可选字段） |

## 3. 标准导入流程（5 步）

```mermaid
flowchart LR
    A[1.核实源表<br/>结构/枚举/空值] --> B[2.建 Milvus 集合<br/>schema按字段定制]
    B --> C[3.构造语义文本<br/>名称+类型+前提+命中+击中描述]
    C --> D[4.bge 批量嵌入<br/>512维 归一化]
    D --> E[5.按主键 upsert<br/>幂等可重跑]
    E --> F[6.检索验证<br/>典型问题命中率]
```

### 步骤 1-2：集合 schema 设计

代码：`app/rag/engine_rule_store.py::EngineRuleVectorStore`

原则：**向量列 + 检索展示/过滤所需的元数据列**，不必把源表 22 列全搬过来。

| Milvus 字段 | 类型 | 来源 | 作用 |
|---|---|---|---|
| rule_code | VARCHAR(128) PK | qc_rule.rule_code | 幂等 upsert 键 |
| embedding | FLOAT_VECTOR(512) | bge 生成 | COSINE 检索 |
| rule_name | VARCHAR(512) | rule_name | 展示 |
| content | VARCHAR(65535) | 拼接全文 | 备用全文/溯源 |
| hit_desc | VARCHAR(4096) | hit_desc | 击中描述 |
| doc_type | VARCHAR(64) | doc_type | 过滤 |
| rule_type/category/use_case | INT16 | 同名字段 | 标量过滤 |
| negative/custom_flag | INT8 | 同名字段 | 否决/自定义标记 |
| index_score/composite_score | FLOAT | 同名字段 | 建议分值 |
| version | VARCHAR(64) | version | 版本 |

索引：embedding 列 `AUTOINDEX + COSINE`，维度必须与 bge-small-zh 的 512 严格一致。

### 步骤 3：语义文本构造（影响召回质量的关键）

不能只向量化 rule_name（太短、缺判定逻辑），也不能只向量化 description（缺文书语境）。实际拼接（`scripts/import_engine_rules.py::build_embed_text`）：

```text
质控规则：检验报告危急值处理病程记录完整性质检
规则类型：完整性
适用文书类型编码：3
【前提条件】检验报告有危机值
【命中条件】在病程中未找到对应危急值项目的处理记录，则命中该质控规则
击中描述：【检验报告】有危机值记录，在病程中未找到对应危急值项目的处理记录
```

要点：
1. **数字枚举翻译成中文标签**（rule_type 1→合规性…），提升语义匹配；
2. 保留原文的【前提条件】【命中条件】结构词，对模型理解规则判定逻辑也有帮助；
3. doc_type 是数字编码时，靠 rule_name 本身已含的文书名补语义（如"术后首程与手术记录…"）；
4. 空字段自动跳过（expand_content 99% 空，不强制）。

### 步骤 4：嵌入

- 模型：本地 `BAAI/bge-small-zh-v1.5`（512 维，normalize_embeddings=True，与 COSINE 对齐）；
- 批量：`embed_texts(texts, batch_size=64)`，CPU 线程池异步执行，2059 条约 1 分钟；
- **内网坑**：sentence-transformers 启动会联网检查模型更新，代理不稳时抛 `ProxyError 503`。
  已在 `app/llm/embedder.py` 固化：检测到本地缓存存在即自动设置 `HF_HUB_OFFLINE=1`；
  命令行手动跑可 `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python ...`。

### 步骤 5：幂等写入

- 用 `upsert`（按主键 rule_code）而非 insert：脚本可随时重跑，重复执行即覆盖不产生脏数据；
- 分批（每批 32 条）提交，避免单次 RPC 过大；
- 写完后 `num_entities` 可能因统计延迟显示 0，`collection.flush()` 后或直接检索验证为准。

## 4. 一键执行

```bash
cd backend
.venv/bin/python scripts/import_engine_rules.py
# 已验证输出：读取 2059 条 → bge 嵌入 → 分批 upsert → 集合实体数 2059
```

## 5. 检索使用

代码：`EngineRuleVectorStore.similarity_search(query_embedding, top_k, rule_type=None)`

```python
vec = await get_embedder().aembed_query("检验危急值没有处理记录")
hits = EngineRuleVectorStore().similarity_search(vec, top_k=3)
# → ZZJC_001 检验报告危急值处理病程记录完整性质检 (0.712)
#   ZZJC_007 危急值处置病程记录及时性质检 (0.702)
```

支持按 rule_type 标量过滤（只召回及时性规则传 rule_type=2）。

实测命中样例：

| 自然语言查询 | Top1 命中 | 分数 |
|---|---|---|
| 检验危急值没有处理记录 | ZZJC_001 危急值处理病程记录完整性 | 0.712 |
| 术后首次病程与手术记录部位 | BZBW_005 术后首程与手术记录病灶部位一致性 | 0.759 |
| 入院诊断和出院诊断不一致 | BASY_272 出院诊断与出院记录一致性 | 0.753 |
| 知情同意书患者签名 | ZQTYS_001 授权知情同意书完整性 | 0.731 |
| 抢救记录6小时补记 | QJJL_003 抢救记录完成及时性 | 0.597 |

## 6. 新增规则库 / 规则更新怎么办（复用清单）

1. **新规则库**：复制本流程——加 DSN 配置（`config.py` + `.env`）→ 新建独立集合（别复用）→ 写 build_embed_text → upsert；
2. **规则增量更新**：脚本按 rule_code upsert 天然支持；建议加 `WHERE update_time >= 上次时间` 的增量模式做定时任务；
3. **规则删除**：源表删除后 Milvus 不会自动同步，需按 rule_code 调 `collection.delete('rule_code in ["..."]')`（可参考 qc_rules 的 delete_by_ids）；
4. **换 embedding 模型/维度变了**：必须 drop 集合重建（512 维与旧向量不兼容），重跑导入；
5. **规则文本修订**：rule_code 不变则 upsert 覆盖该条向量。

## 7. 与其他规则表的关系（库内还有的备份表）

db_quality_ctrl_test 中另有 qc_rule_0713 / qc_rule_20260730_cdb / qc_rule_copy1 等历史备份表，
**本次只导入正式表 qc_rule**。若需导入某个快照版本，改脚本中的表名并把 version 写入集合即可区分，
不要与 1.0 正式版混在同一集合（或用 version 标量字段过滤）。

## 8. 相关代码索引

| 文件 | 职责 |
|---|---|
| `app/core/config.py` | qc_database / qc_dsn / milvus_vector_dim |
| `app/infra/qc_mysql.py` | qc_rule 库只读连接与探活 |
| `app/rag/engine_rule_store.py` | qc_engine_rules 集合：建表/upsert/检索 |
| `app/llm/embedder.py` | bge 本地嵌入、离线模式、分批编码 |
| `scripts/import_engine_rules.py` | 一键幂等导入脚本（本手册的可执行版本） |
| `app/rag/vector_store.py` | 规范条文集合 qc_rules（对照参考） |

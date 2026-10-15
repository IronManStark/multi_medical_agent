# 08 · 数据与存储设计

## 1. 存储全景与职责

| 存储 | 实例 | 库/集合 | 职责 | 访问方式 |
|---|---|---|---|---|
| MySQL | 10.211.55.4:3306 | `medical_agent` | 平台业务：会话/消息/规范元数据/质检报告 | 读写（独立 engine） |
| MySQL | 10.211.55.4:3306 | `db_emr_zhangzhou` | HIS 真实患者与文书（约 1.2 万次住院 / 617 万文书） | **只读**（独立 engine） |
| Milvus | 10.211.55.4:19530 | `qc_rules` | 规范条文 512 维向量 | pymilvus |
| Redis | 10.211.55.4:6379 | db0 | 会话缓存、Agent 工作态 | redis-py asyncio |
| Elasticsearch | 10.211.55.4:9200 | —（预留） | 未来文书全文检索 | AsyncElasticsearch |
| MinIO | 10.211.55.4:9000 | bucket: milvus-medical | Milvus 对象存储（复用既有实例） | Milvus 内部访问 |

## 2. 平台业务库表（medical_agent）

代码：`app/models/*.py`（SQLAlchemy 2.0 声明式）

| 表 | 代码 | 关键字段/说明 |
|---|---|---|
| patient | `patient.py::Patient` | 平台患者主索引（patient_no 唯一） |
| admission | `patient.py::Admission` | 平台住院就诊（admission_no 唯一，FK patient） |
| medical_document | `medical_document.py` | 平台侧文书键值（预留 ES 正文映射：es_index/es_doc_id） |
| chat_session | `chat_session.py::ChatSession` | 会话：agent_id / model_name / **visit_no(绑定HIS住院号)** / patient_id |
| chat_message | `chat_session.py::ChatMessage` | 消息：role / content / model_name |
| qc_regulation_rule | `regulation.py` | 规范条文元数据（见 RAG 文档） |
| qc_report | `qc_report.py::QcReport` | 质检报告主表 |
| qc_report_finding | `qc_report.py::QcReportFinding` | 报告缺陷明细（FK qc_report.id） |

公共字段：所有业务表带 `id(BigInteger PK)`、`created_at`、`updated_at`（`base.py` 的 PkMixin/TimestampMixin）。

### 2.1 qc_report / qc_report_finding

```
qc_report
├─ report_uuid(唯一,对外)  session_uuid  visit_no  chart_no
├─ patient_name/department/admit_time/discharge_time/document_total
├─ score(5,1)  grade(甲/乙/丙)  veto(单项否决)
├─ summary(结论)  report_md(完整报告)  plan_json(质检计划)
└─ model_used / 时间戳

qc_report_finding
├─ report_id(FK→qc_report.id, 类型必须一致为 BigInteger)
├─ source(deterministic/llm)  severity(A/B/C)  veto
├─ rule_code  dimension  doc_name  title  detail  suggestion
└─ deduction(5,1 参考扣分)
```

> 踩坑记录：外键列类型必须与主表主键一致（曾把 report_id 写成 Integer 而主键是 BigInteger，MySQL 报 errno 3780 外键不兼容）。

### 2.2 迁移方式
当前用 `scripts/init_mysql.py`：
1. `CREATE DATABASE IF NOT EXISTS`；
2. `Base.metadata.create_all`（新表自动建）；
3. 后加列走 information_schema 判断后 `ALTER TABLE ADD COLUMN`（MySQL 原生不支持 `ADD COLUMN IF NOT EXISTS`，已踩坑修正）。
正式生产建议引入 Alembic 做版本化迁移。

## 3. HIS 只读库（db_emr_zhangzhou）

代码：`app/his/models.py`（独立 `HisBase`，**不参与 create_all**）

### 3.1 emr_patient_basic_info（一行 = 一次住院）
核心键：
- `visit_no`：本次住院编号（住院号，每次住院变化）——**质检边界键**；
- `chart_no`：患者编号（同一患者多次住院不变）；
关键字段：pt_name、sex(1男2女)、age、admit_time、in_dept_time、discharge_time、
department_name、ward_name、bed、zz/zy/zg_physician_name(主治/住院/主管)、
inhospital_status(0在院1预出院2已出院)、surgical_patient、tag(json 病历标签)。

### 3.2 emr_blws_med_record（文书元数据，617 万行）
- 关联：`visit_no`（索引）、`med_record_id`（唯一）；
- 类型：sub_record_type_name / content_name（文书名，带模板后缀）；
- 时间：`case_time`（**医生填写时间，时限检查依据**）、record_time（创建）、sign_date；
- 状态：`del`（0有效1作废，列名是 SQL 保留字故 ORM 显式映射为 del_flag）、save_status(0暂存1提交)；
- 正文：content/original_content（多数情况为空，作兜底）。

### 3.3 emr_blws_med_record_data（文书解析正文）
- `med_record_id`（索引）关联，`content` 为纯文本正文；
- **结构易变**：该表由 HIS ETL 维护，开发期间观察到 `original_content` 列被移除，因此 ORM 只映射稳定列，正文做三级兜底（见记忆文档 4.4）。

### 3.4 只读隔离策略
- 独立 `his_engine`（pool_size=3）+ `HisSessionFactory`；
- 应用代码只 SELECT，仓储层不提供任何写入方法；
- 健康检查 `ping_his()` 只做 `SELECT DATABASE()` + `COUNT(*)` 轻量探活。

### 3.5 大表查询纪律
emr_blws_med_record 617 万行，所有查询必须命中 visit_no 索引；仓储层没有任何不带 visit_no 的文书全表扫描；检索住院走 patient 表（1.2 万行）。

## 4. 向量库集合（Milvus qc_rules）

见 [05 RAG 设计](./05-rag-design.md#5-milvus-集合结构)。主键 `rule_id={source}:{rule_code}:{version}` 保证跨版本幂等 upsert。

## 5. Redis 键设计

| key | 值 | TTL | 写入点 |
|---|---|---|---|
| `session:{session_uuid}` | 会话元信息 JSON | 3600 | 创建会话 |
| `agent_state:{session_uuid}` | 工作态(visit_no/scope/intent) | 7200 | 每轮编排结束 |

## 6. 配置与密钥

`backend/.env`（gitignore，不入库）：MySQL/ES/Redis 连接、Milvus 开关与地址、
LLM_MODELS(JSON 多模型数组)、Embedding provider、HIS_DATABASE。
`.env.example` 仅占位。详见 [10 部署文档](./10-deployment-and-api.md)。

## 7. ER 关系简图

```mermaid
erDiagram
    patient ||--o{ admission : "1:N"
    admission ||--o{ medical_document : "1:N(预留)"
    chat_session ||--o{ chat_message : "1:N"
    qc_report ||--o{ qc_report_finding : "1:N"
    qc_regulation_rule ||..o{ qc_report_finding : "rule_code 引用(逻辑)"
    HIS_patient_visit ||..o{ HIS_med_record : "visit_no"
    HIS_med_record ||..|| HIS_med_record_data : "med_record_id"
    chat_session {
      string visit_no "逻辑关联 HIS visit_no(跨库不建FK)"
    }
    qc_report {
      string visit_no "冗余快照,跨库不建FK"
    }
```

跨 MySQL 库（medical_agent ↔ db_emr_zhangzhou）不建物理外键，通过 visit_no 逻辑关联，并在报告表冗余患者快照，避免 HIS 数据变动影响已归档报告。

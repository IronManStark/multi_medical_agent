# 13. 体检报告解读 Agent 设计与运维说明

## 13.1 能力与边界

- 上传 **PDF / Word(.docx) / Excel(.xlsx) / JPG·PNG·BMP·WEBP·TIFF 图片 / TXT·MD·CSV** 体检报告；
- 后端真实解析报告文本 → LLM 仅做指标**誊抄**（不改数值/不判异常）→
  系统按"报告自带参考范围 → 院内参考范围表"**确定性判读**高/低/定性异常 →
  LLM 基于判读结果生成通俗解读、复查与生活方式建议，支持解读后多轮追问；
- 旧版二进制 `.doc` 不支持，接口会提示"另存为 .docx 或 PDF"；
- 边界：健康科普参考，不下确诊、不荐处方药。

## 13.2 文件解析管线（app/parsers/report_parser.py，单一事实源）

| 类型 | 解析方式 | 备注 |
|---|---|---|
| txt/md/csv | utf-8 → gb18030 回退解码 | |
| PDF | pypdf 抽文本层 → **文本质量门控**（可读字符占比≥0.9）→ 不达标用 PyMuPDF 复抽 → 仍不可用则渲染页面 OCR | 扫描件/乱码自动转 OCR，默认识别前 10 页（`REPORT_OCR_MAX_PAGES`） |
| docx | python-docx 段落 + 表格 | 纯图片 docx 会提示转 PDF |
| xlsx | openpyxl 全工作表按行拼接 | |
| 图片 | RapidOCR（onnxruntime CPU，模型随 pip 包内置，无需系统依赖） | 按坐标上→下排序 |

- 上传接口：`POST /api/v1/physical-reports/upload`（multipart，≤ `REPORT_MAX_MB`=20MB），
  OCR 在 `asyncio.to_thread` 执行不阻塞事件循环；
- 文件落盘 `backend/uploads/physical_reports/`（uuid 命名，不入库项目目录，已加入 .gitignore）；
- 查询接口：`GET /api/v1/physical-reports/{uuid}`。

## 13.3 指标判读口径（确定性闸门）

1. LLM 抽取的每项指标必须含 `name/value/unit/reference`，禁止补造参考范围；
2. `app/physical/reference.py` 判读：
   - 报告打印了数值区间（`3.5-9.5`、`<5.2`、`≥120`）→ **优先用报告区间**；
   - 否则按指标名匹配 MySQL `lab_reference`（标准名→别名→包含，支持性别分行取并集）；
   - 定性结果（阴性/阳性/+-~+++）按库内 `ref_text` 判读；
   - 无法判读标记 `unknown`，前端显示"待核对"，LLM 不得武断称异常；
3. 单次 LLM 调用有 150s 硬超时墙（`asyncio.wait_for`），超时降级为系统确定性指标小结，
   避免外部模型偶发长挂让用户无限等待（SSE 心跳期间仍保持连接）。

## 13.4 数据模型

- `physical_report`：上传记录、解析方式、`parsed_text`（唯一事实源）、`indicators`(JSON)、解读结论；
- `lab_reference`：检验指标参考范围知识库（40 条成人常用指标种子，覆盖血/尿/肝/肾/糖/脂/甲功/肿瘤标志物）。

## 13.5 后续维护方案（基础数据由科室/运营维护，研发只维护通道）

### 参考范围 lab_reference

- 直接对 MySQL `lab_reference` 做增删改（幂等种子脚本：
  `backend/.venv/bin/python scripts/seed_lab_reference.py`，可重复执行）；
- 字段口径：
  - 性别差异用两行（item_code 加 `-M/-F`，name 相同），患者性别未知时自动取并集区间（宁松勿紧）；
  - 数值型填 `ref_low/ref_high`（单侧留空），定性型填 `ref_text`（如"阴性"）；
  - `aliases` 写报告中常见写法/缩写，顿号分隔；
  - `clinical_note` 写升高/降低的临床提示，解读会优先引用；
- 参考范围有缓存（120s TTL），维护后最长 2 分钟生效或重启服务即时生效；
- 上线前应由检验科按本院设备/试剂口径核对（不同医院区间不同，报告自带范围始终优先）。

### 解析与模型

- OCR 模型随 rapidocr-onnxruntime 内置，无需额外下载；识别率不足时可考虑升级模型或接入院内 OCR 服务；
- 抽取/解读提示词在 `app/agents/physical_report/prompts.py`，调整输出结构时同步前端 `ReportIndicator` 类型；
- 大文件/多页扫描件通过 `.env` 的 `REPORT_MAX_MB`、`REPORT_OCR_MAX_PAGES` 控制。

### 前端

- 对话工作台选择「体检报告解读 Agent」后头部出现上传组件（`ReportUploader.vue`）；
- 回答气泡下的指标面板：异常标签 + 「全部指标」表格（分组/项目/结果/参考/判读，异常值红橙色）。

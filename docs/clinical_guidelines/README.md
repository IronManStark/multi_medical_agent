# 诊疗指南 / 健康科普文档目录（clin_guideline_kb 数据源）

本目录的 Markdown 文档由 `backend/scripts/ingest_clinical_guidelines.py` 切块向量化，
供「智能问诊 Agent」在鉴别评估时检索权威依据。**本目录默认不含正式内容**，
请由医务/运营按下列规范补充来源可靠、标注版本的资料。

## 文件规范

- 文件名：`来源_标题_版本.md`，例如 `中华医学会_急性胃肠炎诊疗指南_2024.md`；
  文件名即 `source`，同名文件重新导入会自动替换旧块。
- 编码 UTF-8；文内第一个 `#` 一级标题作为文档标题；
- 每个 `##` 二级标题下的内容切成一个检索块（约 900 字，超长自动按段落再切）；
- 建议结构：

```markdown
# 急性胃肠炎诊疗指南（科普版）

## 典型表现
……

## 红旗症状与就医时机
……

## 家庭处理与补液
……

## 建议检查
……
```

## 导入与维护

```bash
cd backend
.venv/bin/python scripts/ingest_clinical_guidelines.py            # 扫描本目录
.venv/bin/python scripts/ingest_clinical_guidelines.py 文件.md     # 导入指定文件
```

- chunk 主键为 `source+章节+内容` 的 hash，内容不变重复导入不会产生重复；
- 删除某文件的向量：删除文件后重新执行脚本不会自动清理，可在 Milvus 中
  按 `source == "文件名"` 删除（或维护台后续提供按来源删除能力）；
- 内容要求：只放有明确出处的指南/共识/权威科普，标注来源与年份；
  向量召回仅用于“找依据”，最终回答由模型基于召回原文组织，召回为空不得编造。

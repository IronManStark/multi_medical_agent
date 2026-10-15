"""将质控引擎预置规则 db_quality_ctrl_test.qc_rule 向量化导入 Milvus。

流程（幂等，可重复执行）：
1. 从 qc_rule 读取全部有效规则（rule_code 唯一）；
2. 构造语义文本（规则名+类型标签+前提/命中条件+击中描述+拓展内容）；
3. bge-small-zh 批量嵌入（512维）；
4. upsert 到 Milvus 集合 qc_engine_rules（主键 rule_code，重复执行即覆盖）。

用法：backend/.venv/bin/python scripts/import_engine_rules.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app.infra.qc_mysql import qc_engine
from app.llm.embedder import get_embedder
from app.rag.engine_rule_store import EngineRuleVectorStore

BATCH_SIZE = 32

RULE_TYPE_LABEL = {
    1: "合规性",
    2: "及时性",
    3: "完整性",
    4: "相似性",
    5: "一致性",
    0: "其他",
    -1: "自定义",
}


def build_embed_text(r: dict) -> str:
    """把一条机器规则拼成语义友好的检索文本。"""
    type_label = RULE_TYPE_LABEL.get(r["rule_type"], "")
    parts = [f"质控规则：{r['rule_name']}"]
    if type_label:
        parts.append(f"规则类型：{type_label}")
    if r["doc_type"]:
        parts.append(f"适用文书类型编码：{r['doc_type']}")
    desc = (r["rule_description"] or "").strip()
    if desc:
        parts.append(desc)  # 已含【前提条件】【命中条件】结构
    hit = (r["hit_desc"] or "").strip()
    if hit and hit not in desc:
        parts.append(f"击中描述：{hit}")
    expand = (r["expand_content"] or "").strip()
    if expand:
        parts.append(f"相关知识：{expand}")
    return "\n".join(parts)


async def main() -> None:
    async with qc_engine.connect() as conn:
        rows = (
            await conn.execute(
                text("""
                    SELECT rule_code, rule_name, rule_description, rule_type, doc_type,
                           use_case, category, hit_desc, `negative`, custom_flag,
                           index_score, composite_score, version, expand_content
                    FROM qc_rule
                    WHERE rule_code IS NOT NULL AND rule_code <> ''
                      AND rule_name IS NOT NULL AND rule_name <> ''
                """)
            )
        ).mappings().all()
    rules = [dict(r) for r in rows]
    print(f"[1/4] 读取 qc_rule {len(rules)} 条")

    store = EngineRuleVectorStore()
    if not store.ensure_collection():
        print("[ERROR] Milvus 集合初始化失败")
        return

    embedder = get_embedder()
    texts = [build_embed_text(r) for r in rules]
    print(f"[2/4] bge 批量嵌入 {len(texts)} 条（批大小 {BATCH_SIZE}）...")
    vectors = await embedder.embed_texts(texts, batch_size=BATCH_SIZE)
    print(f"      向量维度 {len(vectors[0])}")

    milvus_rows = [
        {
            "rule_code": r["rule_code"],
            "rule_name": (r["rule_name"] or "")[:512],
            "content": build_embed_text(r)[:65535],
            "hit_desc": (r["hit_desc"] or "")[:4096],
            "doc_type": str(r["doc_type"] or "")[:64],
            "rule_type": int(r["rule_type"]) if r["rule_type"] is not None else 0,
            "category": int(r["category"]) if r["category"] is not None else 0,
            "use_case": int(r["use_case"]) if r["use_case"] is not None else 0,
            "negative": int(r["negative"]) if r["negative"] is not None else 0,
            "custom_flag": int(r["custom_flag"]) if r["custom_flag"] is not None else 0,
            "index_score": float(r["index_score"] or 0),
            "composite_score": float(r["composite_score"] or 0),
            "version": (r["version"] or "1.0")[:64],
        }
        for r in rules
    ]

    print("[3/4] 分批 upsert Milvus ...")
    total = 0
    for i in range(0, len(milvus_rows), BATCH_SIZE):
        n = store.upsert_rules(
            milvus_rows[i : i + BATCH_SIZE], vectors[i : i + BATCH_SIZE]
        )
        total += n
        print(f"      {min(i + BATCH_SIZE, len(milvus_rows))}/{len(milvus_rows)}")

    print(f"[4/4] 完成，集合实体数 {store.count()}，本次写入 {total} 条")
    await qc_engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

"""质控规范条文入库脚本（幂等）。

流程：
1. qc_regulation_rule 表不存在则建表；
2. 种子条文按 (rule_code, version) 写入 MySQL（已存在不覆盖，保留手工维护内容）；
3. 未向量化(embedded=False)的条文经本地 bge 模型批量向量化，upsert 进 Milvus；
4. 回写 embedded=True。

用法（backend/ 目录）：
    .venv/bin/python scripts/ingest_qc_rules.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.infra.milvus import connect_milvus  # noqa: E402
from app.infra.mysql import SessionFactory, engine  # noqa: E402
from app.llm.embedder import get_embedder  # noqa: E402
from app.models import Base  # noqa: E402
import app.models  # noqa: E402,F401
from app.models.regulation import QcRegulationRule  # noqa: E402
from app.rag.seed_rules import SEED_RULES  # noqa: E402
from app.rag.vector_store import QcRuleVectorStore  # noqa: E402


async def main() -> None:
    # 1) 表结构
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # 2) 元数据入库
    to_embed: list[QcRegulationRule] = []
    async with SessionFactory() as session:
        for item in SEED_RULES:
            exists = (
                await session.execute(
                    select(QcRegulationRule).where(
                        QcRegulationRule.rule_code == item["rule_code"],
                        QcRegulationRule.version == item["version"],
                    )
                )
            ).scalar_one_or_none()
            if exists is None:
                row = QcRegulationRule(
                    rule_code=item["rule_code"],
                    source=item["source"],
                    version=item["version"],
                    chapter=item.get("chapter"),
                    title=item["title"],
                    content=item["content"],
                    severity=item.get("severity", "B"),
                    score_weight=item.get("score_weight"),
                    check_dimension=item.get("check_dimension"),
                    need_confirm=item.get("need_confirm", False),
                    active=True,
                    embedded=False,
                )
                session.add(row)
                to_embed.append(row)
            elif not exists.embedded:
                to_embed.append(exists)
        await session.commit()
        for row in to_embed:
            await session.refresh(row)

    print(f"[OK] MySQL 条文总数 {len(SEED_RULES)}，待向量化 {len(to_embed)} 条")
    if not to_embed:
        print("[SKIP] 全部条文已向量化，结束")
        return

    # 3) Milvus 连接与集合
    if not connect_milvus():
        print("[ERROR] 无法连接 Milvus，请检查 MILVUS_ENABLED/host/port 及部署状态")
        return
    store = QcRuleVectorStore()
    if not store.ensure_collection():
        print("[ERROR] Milvus 集合初始化失败")
        return

    # 4) 批量向量化并 upsert
    embedder = get_embedder()
    texts = [f"{r.title}。{r.content}" for r in to_embed]
    vectors = await embedder.embed_texts(texts)
    rows = [
        {
            "rule_id": f"{r.source}:{r.rule_code}:{r.version}",
            "source": r.source,
            "version": r.version,
            "title": r.title,
            "content": r.content,
        }
        for r in to_embed
    ]
    written = store.upsert_rules(rows, vectors)
    print(f"[OK] Milvus upsert {written} 条向量（dim={len(vectors[0]) if vectors else 0}）")

    # 5) 回写 embedded
    async with SessionFactory() as session:
        for r in to_embed:
            row = await session.get(QcRegulationRule, r.id)
            if row:
                row.embedded = True
        await session.commit()
    print("[DONE] 规范知识库入库完成")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

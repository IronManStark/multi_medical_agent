"""导入官方《浙江省住院病历质量检查评分表（2021版）》条文。

流程（幂等，可重跑）：
1. 解析 Excel 得 141 条评分细则；
2. upsert 到 qc_regulation_rule（source=zhejiang_score, version=2021, need_confirm=0）；
3. 停用旧的 4 条模板条文（ZJ-TPL-*，active=0），并从 Milvus 删除其向量；
4. 141 条批量向量化后 upsert 进 Milvus；
5. 回写 embedded=1。

用法：backend/.venv/bin/python scripts/import_zhejiang_2021.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.infra.milvus import connect_milvus
from app.infra.mysql import SessionFactory, engine
from app.llm.embedder import get_embedder
from app.models import Base
from app.models.regulation import QcRegulationRule
from app.rag.parse_score_sheet import load_rules
from app.rag.vector_store import QcRuleVectorStore

VERSION = "2021"
SOURCE = "zhejiang_score"


def build_title_and_content(rule) -> tuple[str, str]:
    detail_short = rule.detail[:28]
    title = f"{rule.item_name}·{detail_short}"
    penalty = "单项否决（扣10分）" if rule.veto else f"扣 {rule.deduction:g} 分"
    req = rule.requirement or "（见评分说明）"
    content = (
        f"【{rule.chapter} · {rule.item_name}】检查要求：{req}\n"
        f"评分说明：{rule.detail}（{penalty}）"
    )
    return title[:250], content


async def ensure_schema() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # is_veto 列兼容旧库
        from sqlalchemy import text

        exists = (
            await conn.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='qc_regulation_rule' "
                    "AND COLUMN_NAME='is_veto'"
                )
            )
        ).scalar_one()
        if not exists:
            await conn.execute(
                text(
                    "ALTER TABLE qc_regulation_rule ADD COLUMN is_veto TINYINT(1) NOT NULL DEFAULT 0 "
                    "COMMENT '是否单项否决项' AFTER score_weight"
                )
            )
            print("[OK] 新增 qc_regulation_rule.is_veto 列")


async def main() -> None:
    rules = load_rules()
    print(f"[1/5] 解析评分表 {len(rules)} 条（否决 {sum(r.veto for r in rules)} 条）")
    await ensure_schema()

    to_embed: list[QcRegulationRule] = []
    async with SessionFactory() as session:
        for r in rules:
            title, content = build_title_and_content(r)
            existing = (
                await session.execute(
                    select(QcRegulationRule).where(
                        QcRegulationRule.rule_code == r.rule_code,
                        QcRegulationRule.version == VERSION,
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                row = QcRegulationRule(
                    rule_code=r.rule_code,
                    source=SOURCE,
                    version=VERSION,
                    chapter=f"{r.chapter} / {r.item_name}",
                    title=title,
                    content=content,
                    severity=r.severity,
                    score_weight=r.deduction,
                    is_veto=r.veto,
                    check_dimension=r.dimension,
                    need_confirm=False,
                    active=True,
                    embedded=False,
                )
                session.add(row)
                to_embed.append(row)
            else:
                # 官方条文覆盖更新（Excel 可能修订）
                existing.chapter = f"{r.chapter} / {r.item_name}"
                existing.title = title
                existing.content = content
                existing.severity = r.severity
                existing.score_weight = r.deduction
                existing.is_veto = r.veto
                existing.check_dimension = r.dimension
                existing.need_confirm = False
                existing.active = True
                to_embed.append(existing)
        await session.commit()
        await session.refresh_all() if hasattr(session, "refresh_all") else None
        # 重新取以拿到 id
        refreshed = (
            await session.execute(
                select(QcRegulationRule).where(
                    QcRegulationRule.source == SOURCE,
                    QcRegulationRule.version == VERSION,
                )
            )
        ).scalars().all()
        to_embed = list(refreshed)
    print(f"[2/5] MySQL upsert {len(to_embed)} 条官方条文（version={VERSION}）")

    # 停用旧模板
    async with SessionFactory() as session:
        old = (
            await session.execute(
                select(QcRegulationRule).where(
                    QcRegulationRule.source == SOURCE,
                    QcRegulationRule.rule_code.like("ZJ-TPL-%"),
                )
            )
        ).scalars().all()
        old_ids = []
        for o in old:
            o.active = False
            old_ids.append(f"{SOURCE}:{o.rule_code}:{o.version}")
        await session.commit()
    print(f"[3/5] 停用旧模板条文 {len(old)} 条")

    # Milvus：删旧模板 + 写官方条文
    if not connect_milvus():
        print("[ERROR] 无法连接 Milvus，向量更新中止（MySQL 已更新）")
        return
    store = QcRuleVectorStore()
    if not store.ensure_collection():
        print("[ERROR] Milvus 集合初始化失败")
        return
    if old_ids:
        try:
            store.delete_by_ids(old_ids)
            print(f"      Milvus 删除旧模板向量 {len(old_ids)} 条")
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] 删除旧向量失败: {exc}")

    embedder = get_embedder()
    texts = [f"{r.title}。{r.content}" for r in to_embed]
    print(f"[4/5] bge 向量化 {len(texts)} 条 ...")
    vectors = await embedder.embed_texts(texts)
    rows_data = [
        {
            "rule_id": f"{r.source}:{r.rule_code}:{r.version}",
            "source": r.source,
            "version": r.version,
            "title": r.title,
            "content": r.content,
        }
        for r in to_embed
    ]
    written = store.upsert_rules(rows_data, vectors)

    # 用 UPDATE 批量回写 embedded（避免跨 session detached 对象不被持久化）
    from sqlalchemy import update

    async with SessionFactory() as session:
        await session.execute(
            update(QcRegulationRule)
            .where(
                QcRegulationRule.source == SOURCE,
                QcRegulationRule.version == VERSION,
            )
            .values(embedded=True)
        )
        await session.commit()
    print(f"[5/5] Milvus upsert {written} 条，embedded 回写完成")


if __name__ == "__main__":
    asyncio.run(main())

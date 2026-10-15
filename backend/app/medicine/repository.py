"""kg_medicine_detail 只读仓储。

三类访问：
1. locate_entities：用户口中的药名（通用名/商品名/口语片段）→ entity_id 解析，
   精确 > 别名整词 > 名称包含，逐级降级；
2. load_leaflets：按 entity_id 确定性回表，把 34 个属性段聚合成结构化药品档案，
   回答内容一律以回表结果为准，向量只负责"找到是哪个药"；
3. iter_all_medicines：全量按键分页扫描（同步向量用），不一次性载入 106 万行。
"""
import logging
from collections.abc import AsyncIterator

from sqlalchemy import text

from app.infra.kb_mysql import kb_engine
from app.medicine.sections import (
    SECTION_CATALOG,
    clean_rich_text,
    section_code_of,
    split_trade_names,
)

logger = logging.getLogger(__name__)

_TABLE = "kg_medicine_detail"
_SECTION_CAP = 8000  # 单段正文最大保留字符（极少见超长检验段），超出截断
_TYPE_CODES = [(t, code) for t, (code, _label) in SECTION_CATALOG.items()]

# 实体须含简介/适应病症/用法用量任一非空正文（排除类目骨架节点，SQL 中外表别名为 t）
_CONTENT_EXISTS_SQL = (
    "AND EXISTS ("
    "  SELECT 1 FROM kg_medicine_detail c "
    "  WHERE c.entity_id = t.entity_id AND c.status=1 "
    "    AND c.type IN (5,17,21) "
    "    AND c.value IS NOT NULL AND TRIM(c.value) <> ''"
    ")"
)


class MedicineLeafletRepository:
    """药品说明书明细只读仓储（全 SELECT，无任何写操作）。"""

    async def count_distinct_medicines(self) -> int:
        async with kb_engine.connect() as conn:
            return int(
                (
                    await conn.execute(
                        text(f"SELECT COUNT(DISTINCT entity_id) FROM {_TABLE} WHERE status=1")
                    )
                ).scalar_one()
            )

    # ---------------------------------------------------------- 药名 → 实体
    async def locate_entities(
        self, keyword: str, limit: int = 5, content_only: bool = False
    ) -> list[dict]:
        """把一个药名关键词解析为药品实体（entity_id + 通用名 + 命中方式）。

        content_only=True 时各匹配级均要求实体有说明书正文（简介/适应症/用法），
        用于精确命中仅为类目骨架时的降级检索。
        """
        kw = (keyword or "").strip()
        if not kw:
            return []
        exact_guard = _CONTENT_EXISTS_SQL if content_only else ""

        async with kb_engine.connect() as conn:
            # 1) 通用名精确（含括号全角/半角差异做一次兜底）
            rows = (
                await conn.execute(
                    text(
                        f"SELECT DISTINCT t.entity_id, t.medicine FROM {_TABLE} t "
                        "WHERE t.status=1 AND t.medicine = :kw "
                        + exact_guard
                    ),
                    {"kw": kw},
                )
            ).all()
            hits = [
                {"entity_id": r[0], "medicine": r[1],
                 "match": "exact" if not content_only else "exact_content"}
                for r in rows
            ]
            if hits:
                return hits[:limit]

            # 2) 商品名/别名：SQL 粗筛后在 Python 内做整词比对，避免子串误命中
            alias_rows = (
                await conn.execute(
                    text(
                        f"SELECT DISTINCT entity_id, medicine, value FROM {_TABLE} "
                        "WHERE status=1 AND type=2 AND value LIKE :like"
                    ),
                    {"like": f"%{kw}%"},
                )
            ).all()
            seen: set[str] = set()
            alias_hits: list[dict] = []
            for entity_id, medicine, value in alias_rows:
                if entity_id in seen:
                    continue
                if kw in split_trade_names(value):
                    seen.add(entity_id)
                    alias_hits.append(
                        {"entity_id": entity_id, "medicine": medicine, "match": "alias"}
                    )
            if alias_hits:
                return alias_hits[:limit]

            # 3) 通用名包含：恒只取有说明书正文的实体（排除同名类目骨架），短名优先
            like_rows = (
                await conn.execute(
                    text(
                        f"SELECT DISTINCT t.entity_id, t.medicine FROM {_TABLE} t "
                        "WHERE t.status=1 AND t.medicine LIKE :like "
                        + _CONTENT_EXISTS_SQL
                        + " ORDER BY CHAR_LENGTH(t.medicine), t.medicine LIMIT :lim"
                    ),
                    {"like": f"%{kw}%", "lim": limit},
                )
            ).all()
            return [
                {"entity_id": r[0], "medicine": r[1], "match": "contains"}
                for r in like_rows
            ]

    # ---------------------------------------------------------- 实体 → 说明书
    async def load_leaflets(
        self,
        entity_ids: list[str],
        *,
        section_whitelist: list[str] | None = None,
    ) -> list[dict]:
        """按 entity_id 批量回表聚合说明书档案。

        section_whitelist 为 None 时取患者咨询高价值段；
        传入段码清单时只取这些段（按焦点收敛上下文）。
        """
        if not entity_ids:
            return []
        wanted_types = None
        if section_whitelist is not None:
            wanted_types = {
                t for t, code in _TYPE_CODES if code in section_whitelist
            }
            # 商品名恒取（档案头部需要）
            wanted_types.add(2)

        async with kb_engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        f"SELECT entity_id, medicine, type, value FROM {_TABLE} "
                        "WHERE status=1 AND entity_id IN :ids ORDER BY entity_id, type"
                    ).bindparams(_bind_in("ids", entity_ids)),
                )
            ).all()

        profiles: dict[str, dict] = {}
        for entity_id, medicine, type_value, value in rows:
            code = section_code_of(type_value)
            if code is None:
                continue
            if wanted_types is not None and int(type_value) not in wanted_types:
                continue
            profile = profiles.setdefault(
                entity_id,
                {"entity_id": entity_id, "medicine": medicine, "sections": {}},
            )
            cleaned = clean_rich_text(value)
            if not cleaned:
                continue
            cleaned = cleaned[:_SECTION_CAP]
            existing = profile["sections"].get(code)
            # 同型多段（如药品分类短名/路径）：保留信息量更大的一条
            if existing is None or len(cleaned) > len(existing):
                profile["sections"][code] = cleaned

        ordered = [profiles[eid] for eid in entity_ids if eid in profiles]
        for p in ordered:
            trade = p["sections"].get("trade_names")
            p["trade_names"] = trade or ""
            p["aliases"] = split_trade_names(trade)
        return ordered

    # ---------------------------------------------------------- 全量扫描
    async def iter_all_medicines(
        self, page_size: int = 8000
    ) -> AsyncIterator[list[dict]]:
        """按 entity_id 键集分页扫描全表，逐页产出聚合后的药品档案。

        页边界可能切断同一实体的行，携带末组到下一页合并后再产出。
        """
        last_entity = ""
        carry: dict | None = None
        async with kb_engine.connect() as conn:
            while True:
                rows = (
                    await conn.execute(
                        text(
                            f"SELECT entity_id, medicine, type, value FROM {_TABLE} "
                            "WHERE status=1 AND entity_id > :last "
                            "ORDER BY entity_id, id LIMIT :lim"
                        ),
                        {"last": last_entity, "lim": page_size},
                    )
                ).all()
                if not rows:
                    break

                page_profiles: dict[str, dict] = {}
                order: list[str] = []
                for entity_id, medicine, type_value, value in rows:
                    code = section_code_of(type_value)
                    profile = page_profiles.get(entity_id)
                    if profile is None:
                        profile = {
                            "entity_id": entity_id,
                            "medicine": medicine,
                            "sections": {},
                        }
                        page_profiles[entity_id] = profile
                        order.append(entity_id)
                    if code is None:
                        continue
                    cleaned = clean_rich_text(value)
                    if not cleaned:
                        continue
                    cleaned = cleaned[:_SECTION_CAP]
                    existing = profile["sections"].get(code)
                    if existing is None or len(cleaned) > len(existing):
                        profile["sections"][code] = cleaned

                last_entity = order[-1]
                ready = [page_profiles[eid] for eid in order]

                # 末组可能被分页截断：并入下一页
                if len(ready) > 1 and carry is not None:
                    if carry["entity_id"] == ready[0]["entity_id"]:
                        carry = _merge_profile(carry, ready[0])
                        ready = ready[1:]
                    batch = [carry] + ready[:-1]
                    carry = ready[-1]
                elif carry is not None:
                    if carry["entity_id"] == ready[0]["entity_id"]:
                        carry = _merge_profile(carry, ready[0])
                        batch = [carry]
                        carry = None
                    else:
                        batch = [carry] + ready[:-1]
                        carry = ready[-1]
                else:
                    batch = ready[:-1]
                    carry = ready[-1]

                if batch:
                    yield batch

        if carry is not None:
            yield [carry]


# ---------------------------------------------------------------- 内部工具


def _bind_in(name: str, values: list[str]):
    """SQLAlchemy 展开 IN 列表（aiomysql 不直接支持 list 绑定）。"""
    from sqlalchemy import bindparam

    return bindparam(
        name,
        value=list(values),
        expanding=True,
    )


def _merge_profile(a: dict, b: dict) -> dict:
    """合并同一 entity_id 跨页的两段聚合结果。"""
    merged_sections = dict(a["sections"])
    for code, text_value in b["sections"].items():
        existing = merged_sections.get(code)
        if existing is None or len(text_value) > len(existing):
            merged_sections[code] = text_value
    return {
        "entity_id": a["entity_id"],
        "medicine": a["medicine"],
        "sections": merged_sections,
    }

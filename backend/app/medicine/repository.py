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
_SECTION_CAP = 8000
_TYPE_CODES = [(t, code) for t, (code, _label) in SECTION_CATALOG.items()]

_CONTENT_EXISTS_SQL = (
    "AND EXISTS ("
    "  SELECT 1 FROM kg_medicine_detail c "
    "  WHERE c.entity_id = t.entity_id AND c.status=1 "
    "    AND c.type IN (5,17,21) "
    "    AND c.value IS NOT NULL AND TRIM(c.value) <> ''"
    ")"
)


class MedicineLeafletRepository:

    async def count_distinct_medicines(self) -> int:
        async with kb_engine.connect() as conn:
            return int(
                (
                    await conn.execute(
                        text(f"SELECT COUNT(DISTINCT entity_id) FROM {_TABLE} WHERE status=1")
                    )
                ).scalar_one()
            )

    async def locate_entities(
        self, keyword: str, limit: int = 5, content_only: bool = False
    ) -> list[dict]:
        kw = (keyword or "").strip()
        if not kw:
            return []
        exact_guard = _CONTENT_EXISTS_SQL if content_only else ""

        async with kb_engine.connect() as conn:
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

    async def load_leaflets(
        self,
        entity_ids: list[str],
        *,
        section_whitelist: list[str] | None = None,
    ) -> list[dict]:
        if not entity_ids:
            return []
        wanted_types = None
        if section_whitelist is not None:
            wanted_types = {
                t for t, code in _TYPE_CODES if code in section_whitelist
            }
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
            if existing is None or len(cleaned) > len(existing):
                profile["sections"][code] = cleaned

        ordered = [profiles[eid] for eid in entity_ids if eid in profiles]
        for p in ordered:
            trade = p["sections"].get("trade_names")
            p["trade_names"] = trade or ""
            p["aliases"] = split_trade_names(trade)
        return ordered

    async def iter_all_medicines(
        self, page_size: int = 8000
    ) -> AsyncIterator[list[dict]]:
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


def _bind_in(name: str, values: list[str]):
    from sqlalchemy import bindparam

    return bindparam(
        name,
        value=list(values),
        expanding=True,
    )


def _merge_profile(a: dict, b: dict) -> dict:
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

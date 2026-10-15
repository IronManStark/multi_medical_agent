"""药品知识库只读连接（knowledge_search_center_prod）。

第三方知识库与平台业务库物理隔离：独立 engine / 连接池，
应用侧只做 SELECT，不建表、不写入、不更新。
"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

kb_engine: AsyncEngine = create_async_engine(
    settings.knowledge_dsn,
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_size=3,
    max_overflow=7,
)

KbSessionFactory = async_sessionmaker(kb_engine, expire_on_commit=False)


async def ping_kb() -> dict:
    try:
        async with kb_engine.connect() as conn:
            db_name = (await conn.execute(text("SELECT DATABASE()"))).scalar_one()
            cnt = (
                await conn.execute(
                    text("SELECT COUNT(DISTINCT entity_id) FROM kg_medicine_detail")
                )
            ).scalar_one()
        return {"status": "ok", "database": db_name, "medicines": cnt}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}


async def close_kb() -> None:
    await kb_engine.dispose()

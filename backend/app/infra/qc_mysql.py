"""质控引擎规则库只读连接（db_quality_ctrl_test.qc_rule）。"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

qc_engine: AsyncEngine = create_async_engine(
    settings.qc_dsn,
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_size=3,
    max_overflow=7,
)

QcSessionFactory = async_sessionmaker(qc_engine, expire_on_commit=False)


async def ping_qc() -> dict:
    try:
        async with qc_engine.connect() as conn:
            db_name = (await conn.execute(text("SELECT DATABASE()"))).scalar_one()
            cnt = (
                await conn.execute(text("SELECT COUNT(*) FROM qc_rule"))
            ).scalar_one()
        return {"status": "ok", "database": db_name, "qc_rules": cnt}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}


async def close_qc() -> None:
    await qc_engine.dispose()

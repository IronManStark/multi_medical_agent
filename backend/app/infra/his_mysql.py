"""HIS 只读数据库连接（db_emr_zhangzhou）。

与平台业务库(medical_agent)物理隔离：独立 engine / session，
应用侧只做 SELECT，不建表、不写入。
"""
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

his_engine: AsyncEngine = create_async_engine(
    settings.his_dsn,
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_size=3,
    max_overflow=7,
)

HisSessionFactory = async_sessionmaker(
    his_engine, expire_on_commit=False, class_=AsyncSession
)


async def ping_his() -> dict:
    from sqlalchemy import text

    try:
        async with his_engine.connect() as conn:
            db_name = (
                await conn.execute(text("SELECT DATABASE()"))
            ).scalar_one()
            cnt = (
                await conn.execute(text("SELECT COUNT(*) FROM emr_patient_basic_info"))
            ).scalar_one()
        return {"status": "ok", "database": db_name, "admissions": cnt}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}


async def close_his() -> None:
    await his_engine.dispose()

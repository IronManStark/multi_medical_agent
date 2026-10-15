"""MySQL 异步引擎与会话工厂（患者 / 住院 / 文书元数据 / 会话）。"""
from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

engine: AsyncEngine = create_async_engine(
    settings.mysql_dsn,
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_size=5,
    max_overflow=10,
    echo=False,
)

SessionFactory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with SessionFactory() as session:
        yield session


async def ping_mysql() -> dict:
    try:
        async with engine.connect() as conn:
            version = (await conn.execute(text("SELECT VERSION()"))).scalar_one()
        return {"status": "ok", "version": version}
    except Exception as exc:  # noqa: BLE001 - 探活需把任何异常转为状态
        return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}


async def close_mysql() -> None:
    await engine.dispose()

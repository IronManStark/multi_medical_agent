"""建库 + 建表脚本。

用法（在 backend/ 目录下）：
    .venv/bin/python scripts/init_mysql.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.infra.mysql import engine  # noqa: E402
from app.models import Base  # noqa: E402
# 导入模型模块以确保全部表注册到 metadata
import app.models  # noqa: E402,F401


async def main() -> None:
    # 1) 建库
    root_engine = create_async_engine(settings.mysql_root_dsn)
    async with root_engine.begin() as conn:
        await conn.execute(
            text(
                f"CREATE DATABASE IF NOT EXISTS {settings.mysql_database} "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        )
    await root_engine.dispose()
    print(f"[OK] 数据库 {settings.mysql_database} 已就绪")

    # 2) 建表
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print(f"[OK] 已创建数据表: {sorted(Base.metadata.tables.keys())}")

    # 3) 对历史库补充后加列（MySQL 原生不支持 ADD COLUMN IF NOT EXISTS，先查字典）
    pending_columns = [
        ("chat_session", "visit_no",
         "VARCHAR(32) NULL COMMENT '绑定的HIS住院号'", "model_name"),
    ]
    async with engine.begin() as conn:
        for table, column, ddl, after_col in pending_columns:
            exists = (
                await conn.execute(
                    text(
                        "SELECT COUNT(*) FROM information_schema.COLUMNS "
                        "WHERE TABLE_SCHEMA=:db AND TABLE_NAME=:t AND COLUMN_NAME=:c"
                    ),
                    {"db": settings.mysql_database, "t": table, "c": column},
                )
            ).scalar_one()
            if exists:
                print(f"[SKIP] 列已存在: {table}.{column}")
                continue
            sql = f"ALTER TABLE {table} ADD COLUMN {column} {ddl} AFTER {after_col}"
            await conn.execute(text(sql))
            print(f"[OK] 已加列: {table}.{column}")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

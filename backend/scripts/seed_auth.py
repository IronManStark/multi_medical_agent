"""预置超级管理员账号（幂等，已存在则跳过）。

用法（在 backend/ 目录下）：
    .venv/bin/python scripts/seed_auth.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.infra.mysql import SessionFactory  # noqa: E402
from app.models.auth import SysUser  # noqa: E402
from app.security.password import hash_password  # noqa: E402


async def main() -> None:
    username = settings.admin_initial_username
    async with SessionFactory() as session:
        exists = (
            (
                await session.execute(
                    select(SysUser).where(SysUser.username == username)
                )
            )
            .scalars()
            .first()
        )
        if exists:
            print(f"[SKIP] 管理员 {username} 已存在")
            return
        session.add(
            SysUser(
                username=username,
                password_hash=hash_password(settings.admin_initial_password),
                display_name="超级管理员",
                is_admin=True,
                enabled=True,
            )
        )
        await session.commit()
    print(
        f"[OK] 已创建超级管理员 {username}"
        f"（初始密码 {settings.admin_initial_password}，请登录后修改）"
    )


if __name__ == "__main__":
    asyncio.run(main())

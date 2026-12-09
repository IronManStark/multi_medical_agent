"""鉴权依赖：解析 JWT、菜单权限校验、管理员校验。"""
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from app.infra.mysql import SessionFactory
from app.models.auth import SysUser, SysUserMenu
from app.security.token import decode_token

_bearer = HTTPBearer(auto_error=False)


async def _load_user(user_id: int) -> SysUser | None:
    async with SessionFactory() as session:
        return (
            (await session.execute(select(SysUser).where(SysUser.id == user_id)))
            .scalars()
            .first()
        )


async def load_user_menus(user_id: int) -> set[str]:
    async with SessionFactory() as session:
        rows = (
            (
                await session.execute(
                    select(SysUserMenu.menu_code).where(SysUserMenu.user_id == user_id)
                )
            )
            .scalars()
            .all()
        )
    return set(rows)


async def get_current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> SysUser:
    if cred is None:
        raise HTTPException(status_code=401, detail="未登录")
    user_id = decode_token(cred.credentials)
    if user_id is None:
        raise HTTPException(status_code=401, detail="登录已过期，请重新登录")
    user = await _load_user(user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="用户不存在")
    if not user.enabled:
        raise HTTPException(status_code=403, detail="账号已被禁用")
    return user


def require_permission(code: str):
    """依赖工厂：校验当前用户拥有指定菜单权限码（admin 豁免）。"""

    async def _check(user: SysUser = Depends(get_current_user)) -> SysUser:
        if user.is_admin:
            return user
        menus = await load_user_menus(user.id)
        if code not in menus:
            raise HTTPException(status_code=403, detail="无权限访问该功能")
        return user

    return _check


async def get_current_admin(user: SysUser = Depends(get_current_user)) -> SysUser:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user

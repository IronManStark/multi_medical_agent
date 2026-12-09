"""登录 / 当前用户 / 菜单清单 / 人员管理 / 菜单权限。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select

from app.infra.mysql import SessionFactory
from app.models.auth import SysUser, SysUserMenu
from app.schemas.auth import (
    LoginRequest,
    LoginResult,
    UserCreate,
    UserMenuSet,
    UserUpdate,
    UserView,
)
from app.schemas.common import ApiResponse
from app.security.deps import get_current_admin, get_current_user, load_user_menus
from app.security.menus import MENU_CATALOG, menu_codes
from app.security.password import hash_password, verify_password
from app.security.token import create_token

auth_router = APIRouter(prefix="/auth", tags=["auth"])
user_router = APIRouter(prefix="/users", tags=["users"])

_VALID_CODES = set(menu_codes())


def _user_view(user: SysUser, menus: set[str]) -> UserView:
    return UserView(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        is_admin=user.is_admin,
        enabled=user.enabled,
        created_at=user.created_at,
        menus=sorted(menus),
    )


async def _menus_map(user_ids: list[int]) -> dict[int, set[str]]:
    if not user_ids:
        return {}
    async with SessionFactory() as session:
        rows = (
            (
                await session.execute(
                    select(SysUserMenu.user_id, SysUserMenu.menu_code).where(
                        SysUserMenu.user_id.in_(user_ids)
                    )
                )
            )
            .all()
        )
    result: dict[int, set[str]] = {}
    for uid, code in rows:
        result.setdefault(uid, set()).add(code)
    return result


async def _get_user(user_id: int) -> SysUser:
    async with SessionFactory() as session:
        user = (
            (
                await session.execute(select(SysUser).where(SysUser.id == user_id))
            )
            .scalars()
            .first()
        )
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    return user


async def _admin_count() -> int:
    async with SessionFactory() as session:
        rows = (
            (
                await session.execute(
                    select(SysUser.id).where(
                        SysUser.is_admin.is_(True), SysUser.enabled.is_(True)
                    )
                )
            )
            .scalars()
            .all()
        )
    return len(rows)


# ---- 登录 / 当前用户 / 菜单清单 ----


@auth_router.post("/login", response_model=ApiResponse)
async def login(payload: LoginRequest) -> ApiResponse:
    async with SessionFactory() as session:
        user = (
            (
                await session.execute(
                    select(SysUser).where(SysUser.username == payload.username)
                )
            )
            .scalars()
            .first()
        )
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if not user.enabled:
        raise HTTPException(status_code=403, detail="账号已被禁用")

    menus = await load_user_menus(user.id)
    token = create_token(user.id)
    return ApiResponse.ok(
        LoginResult(token=token, user=_user_view(user, menus)).model_dump()
    )


@auth_router.get("/me", response_model=ApiResponse)
async def me(user: SysUser = Depends(get_current_user)) -> ApiResponse:
    menus = await load_user_menus(user.id)
    return ApiResponse.ok(_user_view(user, menus).model_dump())


@auth_router.get("/menus", response_model=ApiResponse)
async def list_menus(_: SysUser = Depends(get_current_user)) -> ApiResponse:
    return ApiResponse.ok(
        [{"code": m.code, "name": m.name, "kind": m.kind} for m in MENU_CATALOG]
    )


# ---- 人员管理（仅管理员） ----


@user_router.get("", response_model=ApiResponse)
async def list_users(_: SysUser = Depends(get_current_admin)) -> ApiResponse:
    async with SessionFactory() as session:
        users = (
            (await session.execute(select(SysUser).order_by(SysUser.id)))
            .scalars()
            .all()
        )
    menus_map = await _menus_map([u.id for u in users])
    return ApiResponse.ok(
        [_user_view(u, menus_map.get(u.id, set())).model_dump() for u in users]
    )


@user_router.post("", response_model=ApiResponse)
async def create_user(
    payload: UserCreate, _: SysUser = Depends(get_current_admin)
) -> ApiResponse:
    async with SessionFactory() as session:
        exists = (
            (
                await session.execute(
                    select(SysUser.id).where(SysUser.username == payload.username)
                )
            )
            .scalars()
            .first()
        )
        if exists:
            raise HTTPException(status_code=400, detail="用户名已存在")
        user = SysUser(
            username=payload.username,
            password_hash=hash_password(payload.password),
            display_name=payload.display_name or payload.username,
            is_admin=payload.is_admin,
            enabled=payload.enabled,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
    return ApiResponse.ok(_user_view(user, set()).model_dump())


@user_router.put("/{user_id}", response_model=ApiResponse)
async def update_user(
    user_id: int, payload: UserUpdate, _: SysUser = Depends(get_current_admin)
) -> ApiResponse:
    async with SessionFactory() as session:
        user = (
            (
                await session.execute(select(SysUser).where(SysUser.id == user_id))
            )
            .scalars()
            .first()
        )
        if user is None:
            raise HTTPException(status_code=404, detail="用户不存在")

        # 保护：不允许把最后一个启用的管理员降级/禁用
        if payload.is_admin is False or payload.enabled is False:
            if user.is_admin and user.enabled:
                remain = await _admin_count()
                if remain <= 1:
                    raise HTTPException(status_code=400, detail="至少需保留一个启用的管理员")

        if payload.display_name is not None:
            user.display_name = payload.display_name
        if payload.password is not None:
            user.password_hash = hash_password(payload.password)
        if payload.is_admin is not None:
            user.is_admin = payload.is_admin
        if payload.enabled is not None:
            user.enabled = payload.enabled
        await session.commit()

    menus = await load_user_menus(user.id)
    return ApiResponse.ok(_user_view(user, menus).model_dump())


@user_router.delete("/{user_id}", response_model=ApiResponse)
async def delete_user(
    user_id: int, current: SysUser = Depends(get_current_admin)
) -> ApiResponse:
    if user_id == current.id:
        raise HTTPException(status_code=400, detail="不能删除当前登录账号")
    async with SessionFactory() as session:
        user = (
            (
                await session.execute(select(SysUser).where(SysUser.id == user_id))
            )
            .scalars()
            .first()
        )
        if user is None:
            raise HTTPException(status_code=404, detail="用户不存在")
        if user.is_admin and user.enabled:
            remain = await _admin_count()
            if remain <= 1:
                raise HTTPException(status_code=400, detail="至少需保留一个启用的管理员")
        await session.execute(delete(SysUserMenu).where(SysUserMenu.user_id == user_id))
        await session.delete(user)
        await session.commit()
    return ApiResponse.ok({"deleted": user_id})


@user_router.put("/{user_id}/menus", response_model=ApiResponse)
async def set_user_menus(
    user_id: int, payload: UserMenuSet, _: SysUser = Depends(get_current_admin)
) -> ApiResponse:
    await _get_user(user_id)
    codes = [c for c in payload.menu_codes if c in _VALID_CODES]
    async with SessionFactory() as session:
        await session.execute(delete(SysUserMenu).where(SysUserMenu.user_id == user_id))
        for code in codes:
            session.add(SysUserMenu(user_id=user_id, menu_code=code))
        await session.commit()
    return ApiResponse.ok({"user_id": user_id, "menu_codes": codes})

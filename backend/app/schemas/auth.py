"""登录 / 用户 / 菜单权限相关模型。"""
from datetime import datetime

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserView(BaseModel):
    id: int
    username: str
    display_name: str
    is_admin: bool
    enabled: bool
    created_at: datetime | None = None
    menus: list[str] = Field(default_factory=list)


class LoginResult(BaseModel):
    token: str
    user: UserView


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    display_name: str = Field(default="", max_length=64)
    is_admin: bool = False
    enabled: bool = True


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=64)
    password: str | None = Field(default=None, min_length=1, max_length=128)
    is_admin: bool | None = None
    enabled: bool | None = None


class UserMenuSet(BaseModel):
    menu_codes: list[str] = Field(default_factory=list)

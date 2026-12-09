"""系统用户与菜单权限（登录 / 人员管理 / 功能菜单权限）。"""
from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, PkMixin, TimestampMixin


class SysUser(Base, PkMixin, TimestampMixin):
    __tablename__ = "sys_user"

    username: Mapped[str] = mapped_column(String(64), unique=True, comment="登录名")
    password_hash: Mapped[str] = mapped_column(String(255), comment="密码哈希")
    display_name: Mapped[str] = mapped_column(String(64), comment="显示姓名")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, comment="超级管理员")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")


class SysUserMenu(Base, PkMixin, TimestampMixin):
    __tablename__ = "sys_user_menu"
    __table_args__ = (Index("idx_usermenu_user", "user_id"),)

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id"), comment="所属用户"
    )
    menu_code: Mapped[str] = mapped_column(String(64), comment="菜单权限码")

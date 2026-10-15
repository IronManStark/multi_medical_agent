"""Milvus 连接封装（质控规范向量库）。

第一步 Milvus 暂缓部署：
- MILVUS_ENABLED=false 时所有操作直接降级，不影响其他模块；
- 部署后在 .env 中置 true 并确保网络可达即可自动启用。
"""
import logging

from pymilvus import connections, utility

from app.core.config import settings

logger = logging.getLogger(__name__)

ALIAS = "default"


def connect_milvus() -> bool:
    """惰性建立连接；成功返回 True，任何失败返回 False（不抛出）。"""
    if not settings.milvus_enabled:
        return False
    try:
        if connections.has_connection(ALIAS):
            return True
        kwargs: dict = {"alias": ALIAS, "host": settings.milvus_host, "port": settings.milvus_port}
        if settings.milvus_user:
            kwargs["user"] = settings.milvus_user
            kwargs["password"] = settings.milvus_password
        connections.connect(**kwargs)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("Milvus 连接失败，向量检索将降级: %s", exc)
        return False


async def ping_milvus() -> dict:
    if not settings.milvus_enabled:
        return {"status": "skipped", "detail": "MILVUS_ENABLED=false（暂缓部署）"}
    try:
        ok = connect_milvus()
        if not ok:
            return {"status": "error", "detail": "连接失败"}
        return {"status": "ok", "version": utility.get_server_version(using=ALIAS)}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}


def disconnect_milvus() -> None:
    try:
        if connections.has_connection(ALIAS):
            connections.disconnect(ALIAS)
    except Exception:  # noqa: BLE001
        pass

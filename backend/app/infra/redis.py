"""Redis 异步客户端（会话缓存）。"""
import json
from typing import Any

import redis.asyncio as aioredis

from app.core.config import settings

redis_client: aioredis.Redis = aioredis.from_url(
    settings.redis_url,
    encoding="utf-8",
    decode_responses=True,
    socket_timeout=5,
)


async def ping_redis() -> dict:
    try:
        pong = await redis_client.ping()
        return {"status": "ok" if pong else "error", "version": None}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}


async def cache_set(key: str, value: Any, ttl: int | None = None) -> None:
    await redis_client.set(
        key,
        json.dumps(value, ensure_ascii=False, default=str),
        ex=ttl if ttl is not None else settings.redis_session_ttl,
    )


async def cache_get(key: str) -> Any | None:
    raw = await redis_client.get(key)
    return json.loads(raw) if raw else None


async def close_redis() -> None:
    await redis_client.aclose()

import json
import logging
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.infra.redis import cache_get, cache_set
from app.infra.mysql import SessionFactory
from app.models.chat_session import ChatMessage, ChatSession

logger = logging.getLogger(__name__)

HISTORY_TURNS = 8
WORKING_STATE_TTL = 7200


async def load_conversation_history(session_uuid: str) -> list[dict[str, str]]:
    async with SessionFactory() as session:
        sess = (
            (
                await session.execute(
                    select(ChatSession).where(ChatSession.session_uuid == session_uuid)
                )
            )
            .scalars()
            .first()
        )
        if sess is None:
            return []
        rows = (
            await session.execute(
                select(ChatMessage.role, ChatMessage.content)
                .where(ChatMessage.session_id == sess.id)
                .order_by(ChatMessage.id.desc())
                .limit(HISTORY_TURNS * 2)
            )
        ).all()
    history = [
        {"role": role, "content": content[:2000]}
        for role, content in reversed(rows)
        if role in ("user", "assistant")
    ]
    return history


async def load_working_state(session_uuid: str) -> dict[str, Any]:
    key = f"agent_state:{session_uuid}"
    try:
        state = await cache_get(key)
        return state or {}
    except Exception as exc:  # noqa: BLE001
        logger.warning("工作态读取失败: %s", exc)
        return {}


async def save_working_state(session_uuid: str, patch: dict[str, Any]) -> None:
    key = f"agent_state:{session_uuid}"
    try:
        current = await load_working_state(session_uuid)
        current.update(patch)
        await cache_set(key, current, ttl=WORKING_STATE_TTL)
    except Exception as exc:  # noqa: BLE001
        logger.warning("工作态写入失败: %s", exc)


def history_to_llm_messages(history: list[dict[str, str]]) -> list:
    from langchain_core.messages import AIMessage, HumanMessage

    out = []
    for item in history:
        if item["role"] == "user":
            out.append(HumanMessage(content=item["content"]))
        else:
            out.append(AIMessage(content=item["content"][:4000]))
    return out

"""会话与 SSE 流式对话接口。"""
import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.agents.orchestrator import orchestrator
from app.infra.mysql import SessionFactory
from app.infra.redis import cache_set
from app.models.auth import SysUser
from app.models.chat_session import ChatMessage, ChatSession
from app.security.deps import get_current_user, load_user_menus
from app.security.menus import agent_permission_code
from app.schemas.chat import ChatStreamRequest, SessionCreateRequest, SessionInfo
from app.schemas.common import ApiResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


def _sse(event: dict) -> str:
    # default=str 兜底：任何意外类型（datetime/未await对象等）转字符串，
    # 绝不让 done 事件序列化失败导致整条 SSE 流被中断（浏览器表现为 net::ERR_ABORTED）
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


@router.post("/sessions", response_model=ApiResponse)
async def create_session(
    payload: SessionCreateRequest,
    current_user: SysUser = Depends(get_current_user),
) -> ApiResponse:
    # 专业 Agent 权限校验（admin 豁免）：用户只能开有权限的 Agent 会话
    if not current_user.is_admin:
        code = agent_permission_code(payload.agent_id)
        menus = await load_user_menus(current_user.id)
        if code not in menus:
            raise HTTPException(status_code=403, detail="无权限使用该专业 Agent")

    session_uuid = uuid.uuid4().hex
    async with SessionFactory() as session:
        row = ChatSession(
            session_uuid=session_uuid,
            agent_id=payload.agent_id,
            title=payload.title or "新会话",
            model_name=payload.model_name,
            visit_no=payload.visit_no,
            patient_id=payload.patient_id,
            admission_id=payload.admission_id,
        )
        session.add(row)
        await session.commit()
        await session.refresh(row)

    info = SessionInfo(
        session_uuid=session_uuid,
        agent_id=payload.agent_id,
        title=row.title,
        model_name=payload.model_name,
        visit_no=payload.visit_no,
    )
    try:
        await cache_set(f"session:{session_uuid}", info.model_dump())
    except Exception as exc:  # noqa: BLE001
        logger.warning("会话缓存写入失败(不影响主流程): %s", exc)
    return ApiResponse.ok(info.model_dump())


async def _load_session(session, session_uuid: str) -> ChatSession:
    row = (
        (
            await session.execute(
                select(ChatSession).where(ChatSession.session_uuid == session_uuid)
            )
        )
        .scalars()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return row


@router.post("/stream")
async def chat_stream(payload: ChatStreamRequest) -> StreamingResponse:
    async with SessionFactory() as session:
        sess_row = await _load_session(session, payload.session_uuid)
        session.add(
            ChatMessage(
                session_id=sess_row.id,
                role="user",
                content=payload.message,
                model_name=payload.model_name,
            )
        )
        await session.commit()
        agent_id = sess_row.agent_id
        visit_no = payload.visit_no or sess_row.visit_no
        patient_id = payload.patient_id or sess_row.patient_id
        admission_id = payload.admission_id or sess_row.admission_id
        report_id = payload.report_id

    async def event_gen():
        run_payload = {
            "user_input": payload.message,
            "session_uuid": payload.session_uuid,
            "agent_id": agent_id,
            "model_name": payload.model_name,
            "visit_no": visit_no,
            "patient_id": patient_id,
            "admission_id": admission_id,
            "report_id": report_id,
        }

        queue: asyncio.Queue = asyncio.Queue()
        answer_parts: list[str] = []
        result: dict | None = None

        async def produce() -> None:
            # 编排流式产出 token / done；异常也压入队列统一处理
            try:
                async for evt in orchestrator.run_stream(run_payload):
                    await queue.put(evt)
            except Exception as exc:  # noqa: BLE001
                await queue.put({"type": "error", "data": f"{type(exc).__name__}: {exc}"})
            finally:
                await queue.put(None)

        producer = asyncio.create_task(produce())
        try:
            while True:
                # 15 秒无产出则发 SSE 注释帧保活，防止浏览器/代理断连(ERR_ABORTED)
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                if evt is None:
                    break
                if evt["type"] == "token":
                    answer_parts.append(evt["data"])
                    yield _sse({"type": "token", "data": evt["data"]})
                elif evt["type"] == "done":
                    result = evt["data"]
                elif evt["type"] == "error":
                    yield _sse({"type": "error", "data": evt["data"]})
                    return
        except Exception as exc:  # noqa: BLE001
            logger.exception("对话流处理失败")
            yield _sse({"type": "error", "data": f"{type(exc).__name__}: {exc}"})
            return
        finally:
            if not producer.done():
                producer.cancel()

        if result is None:
            yield _sse({"type": "error", "data": "编排未返回结果"})
            return

        answer = "".join(answer_parts)

        async with SessionFactory() as db:
            s_row = await _load_session(db, payload.session_uuid)
            db.add(
                ChatMessage(
                    session_id=s_row.id,
                    role="assistant",
                    content=answer,
                    model_name=result.get("model_used"),
                )
            )
            await db.commit()

        yield _sse(
            {
                "type": "done",
                "data": {
                    "agent_id": result.get("agent_id"),
                    "intent": result.get("intent"),
                    "model_used": result.get("model_used"),
                    "retrieved_rules": result.get("retrieved_rules", []),
                    "clinical_scope": result.get("clinical_scope"),
                    "medicine_refs": result.get("medicine_refs", []),
                    "consult_stage": result.get("consult_stage"),
                    "urgency": result.get("urgency"),
                    "red_flags": result.get("red_flags", []),
                    "departments": result.get("departments", []),
                    "differential": result.get("differential", []),
                    "profile_summary": result.get("profile_summary", []),
                    "follow_up_question": result.get("follow_up_question"),
                    "report_uuid": result.get("report_uuid"),
                    "report_name": result.get("report_name"),
                    "report_summary": result.get("report_summary"),
                    "score": result.get("score"),
                    "grade": result.get("grade"),
                    "tool_steps": len(result.get("react_trace", [])),
                },
            }
        )

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

"""会话与 SSE 流式对话接口。"""
import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.agents.orchestrator import orchestrator
from app.infra.mysql import SessionFactory
from app.infra.redis import cache_set
from app.models.chat_session import ChatMessage, ChatSession
from app.schemas.chat import ChatStreamRequest, SessionCreateRequest, SessionInfo
from app.schemas.common import ApiResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


def _sse(event: dict) -> str:
    # default=str 兜底：任何意外类型（datetime/未await对象等）转字符串，
    # 绝不让 done 事件序列化失败导致整条 SSE 流被中断（浏览器表现为 net::ERR_ABORTED）
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


@router.post("/sessions", response_model=ApiResponse)
async def create_session(payload: SessionCreateRequest) -> ApiResponse:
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
        try:
            # 编排（含多次模型调用/RAG/HIS聚合，质检场景可达 30~90 秒）放后台任务，
            # 等待期间每 15 秒发 SSE 注释帧保活，防止浏览器/代理因长时间无字节而中断(ERR_ABORTED)
            run_task = asyncio.create_task(
                orchestrator.run(
                    {
                        "user_input": payload.message,
                        "session_uuid": payload.session_uuid,
                        "agent_id": agent_id,
                        "model_name": payload.model_name,
                        "visit_no": visit_no,
                        "patient_id": patient_id,
                        "admission_id": admission_id,
                        "report_id": report_id,
                    }
                )
            )
            while not run_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(run_task), timeout=15)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
            result = run_task.result()
            answer = result.get("answer", "")
            # 分块推送，打通流式链路（后续接 LLM token 流后替换为真实 token 事件）
            step = 18
            for i in range(0, len(answer), step):
                yield _sse({"type": "token", "data": answer[i : i + step]})
                await asyncio.sleep(0.012)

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
        except Exception as exc:  # noqa: BLE001
            logger.exception("对话流处理失败")
            yield _sse({"type": "error", "data": f"{type(exc).__name__}: {exc}"})

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

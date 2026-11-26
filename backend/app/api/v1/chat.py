import json
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import aclosing
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.auth import get_current_user
from app.models.auth import User
from app.crud.agent import InvalidHistoryCursor
from app.database import get_db
from app.exceptions import ConflictError, NotFoundError
from app.schemas.chat import (
    ChatRequest,
    AgentSessionListResponse,
    HistoryResponse,
    SessionCreateRequest,
    SessionResponse,
)
from app.services.conversation_service import ConversationService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["agent"])
_PUBLIC_EVENTS = frozenset({
    "agent_started", "message_delta", "tool_started", "tool_completed",
    "agent_completed", "agent_error",
})


def get_conversation_service(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> ConversationService:
    return ConversationService(db, user.id)


@router.post("/sessions", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
def create_session(
    body: SessionCreateRequest,
    service: ConversationService = Depends(get_conversation_service),
) -> SessionResponse | JSONResponse:
    try:
        return service.create_session(body.title)
    except SQLAlchemyError:
        logger.exception("Agent session creation failed")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("AGENT_SESSION_STORE_UNAVAILABLE", "Agent 会话服务暂不可用，请稍后重试"),
        )


@router.get("/sessions", response_model=AgentSessionListResponse)
def list_sessions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    service: ConversationService = Depends(get_conversation_service),
) -> AgentSessionListResponse | JSONResponse:
    try:
        return service.list_sessions(page, page_size)
    except SQLAlchemyError:
        logger.exception("Agent session list query failed")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("AGENT_SESSION_STORE_UNAVAILABLE", "Agent 会话列表暂不可用，请稍后重试"),
        )


@router.get("/sessions/{session_id}/messages", response_model=HistoryResponse)
def get_history(
    session_id: UUID,
    limit: int = Query(default=30, ge=1, le=100),
    before_id: UUID | None = None,
    service: ConversationService = Depends(get_conversation_service),
) -> HistoryResponse | JSONResponse:
    try:
        return service.get_history(session_id, limit, before_id)
    except NotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=_error_body("AGENT_SESSION_NOT_FOUND", "Agent 会话不存在"),
        )
    except InvalidHistoryCursor:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=_error_body("AGENT_HISTORY_INVALID_CURSOR", "历史消息游标无效，请刷新会话后重试"),
        )
    except SQLAlchemyError:
        logger.exception("Agent history database query failed: session_id=%s", session_id)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("AGENT_HISTORY_UNAVAILABLE", "Agent 会话历史暂不可用，请稍后重试"),
        )


@router.post(
    "/chat",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "SSE 事件流",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        },
        404: {"description": "Agent 会话不存在"},
        409: {"description": "turn_id 状态冲突"},
        503: {"description": "Agent Graph 未初始化"},
    },
)
async def chat(
    request: Request,
    body: ChatRequest,
    service: ConversationService = Depends(get_conversation_service),
):
    graph = getattr(request.app.state, "agent_graph", None)
    if graph is None:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("AGENT_UNAVAILABLE", "Agent Graph 尚未初始化，请稍后重试"),
        )

    try:
        prepared = service.prepare_turn(body.session_id, body.turn_id, body.message)
    except NotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=_error_body("AGENT_SESSION_NOT_FOUND", "Agent 会话不存在"),
        )
    except ConflictError as exc:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=_error_body("AGENT_TURN_CONFLICT", exc.message),
        )
    except SQLAlchemyError:
        logger.exception("Agent user message persistence failed: session_id=%s", body.session_id)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("AGENT_MESSAGE_STORE_UNAVAILABLE", "消息暂时无法保存，请稍后重试"),
        )

    async def event_generator() -> AsyncIterator[str]:
        try:
            async with aclosing(service.stream_turn(graph, prepared)) as events:
                async for event in events:
                    event_type = event.get("type")
                    if event_type not in _PUBLIC_EVENTS:
                        logger.warning("Skipping unsupported agent event: %s", event_type)
                        continue
                    yield _sse(event_type, _sanitize_event(event_type, event))
        except Exception:
            logger.exception("SSE stream failed: session_id=%s", body.session_id)
            yield _sse(
                "agent_error",
                {"code": "STREAM_ERROR", "message": "事件流处理失败"},
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _sse(event: str, data: Mapping[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(dict(data), ensure_ascii=False)}\n\n"


def _error_body(code: str, message: str) -> dict[str, Any]:
    return {"success": False, "error_code": code, "message": message}


def _sanitize_event(event: str, data: Mapping[str, Any]) -> dict[str, Any]:
    """只转发公开事件字段，避免把工具参数和原始结果泄露给前端。"""
    if event == "message_delta":
        return {"content": str(data.get("content", ""))}
    if event == "agent_completed":
        return {"final_response": str(data.get("final_response", ""))}
    if event == "agent_error":
        return {
            "code": str(data.get("code", "AGENT_ERROR")),
            "message": "Agent 执行失败，请稍后重试" if data.get("code") != "MESSAGE_PERSISTENCE_ERROR" else "回答保存失败，请稍后重试",
        }
    if event == "tool_started":
        return {key: data[key] for key in ("tool", "call_id") if key in data}
    if event == "tool_completed":
        return {key: data[key] for key in ("tool", "call_id", "ok") if key in data}
    return {}

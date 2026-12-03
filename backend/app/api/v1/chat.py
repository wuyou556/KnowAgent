import json
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import aclosing
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, UploadFile, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.auth import get_current_user
from app.crud.agent import InvalidHistoryCursor
from app.database import get_db
from app.exceptions import ConflictError, NotFoundError
from app.exceptions.message import DraftNotFoundError
from app.models.auth import User
from app.schemas.chat import (
    ChatRequest,
    DraftConfirmRequest,
    DraftResponse,
    DraftUpdateRequest,
    AgentSessionListResponse,
    HistoryResponse,
    SessionCreateRequest,
    SessionResponse,
)
from app.services.conversation_service import ConversationService
from app.services.message_draft_service import MessageDraftService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["agent"])
_PUBLIC_EVENTS = frozenset({
    "agent_started", "message_delta", "tool_started", "tool_completed",
    "draft_ready", "agent_completed", "agent_error",
})


def get_conversation_service(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ConversationService:
    return ConversationService(db, user.id)



@router.post("/sessions", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
def create_session(
    body: SessionCreateRequest,
    service: ConversationService = Depends(get_conversation_service),
) -> SessionResponse | JSONResponse:
    try:
        return service.create_session(body.title)
    except SQLAlchemyError:
        logger.exception("Agent 会话创建失败")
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
        logger.exception("Agent 会话列表查询失败")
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
        logger.exception("Agent 历史消息查询失败：session_id=%s", session_id)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("AGENT_HISTORY_UNAVAILABLE", "Agent 会话历史暂不可用，请稍后重试"),
        )


@router.get(
    "/sessions/{session_id}/messages/{message_id}/draft",
    response_model=DraftResponse,
)
def get_draft(
    session_id: UUID,
    message_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DraftResponse | JSONResponse:
    try:
        return MessageDraftService(db, user.id, session_id).get_draft(message_id)
    except DraftNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=_error_body("DRAFT_NOT_FOUND", "草稿不存在"),
        )


@router.post(
    "/sessions/{session_id}/messages/{message_id}/draft/confirm",
    response_model=DraftResponse,
)
def confirm_draft(
    session_id: UUID,
    message_id: UUID,
    body: DraftConfirmRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DraftResponse | JSONResponse:
    try:
        return MessageDraftService(db, user.id, session_id).confirm_draft(message_id, body)
    except DraftNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=_error_body("DRAFT_NOT_FOUND", "草稿不存在"),
        )
    except ConflictError as exc:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=_error_body("DRAFT_CONFLICT", exc.message),
        )
    except SQLAlchemyError:
        logger.exception("草稿入库失败：session_id=%s message_id=%s", session_id, message_id)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("DRAFT_STORE_UNAVAILABLE", "草稿暂时无法入库，请稍后重试"),
        )


@router.patch(
    "/sessions/{session_id}/messages/{message_id}/draft",
    response_model=DraftResponse,
)
def update_draft(
    session_id: UUID,
    message_id: UUID,
    body: DraftUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DraftResponse | JSONResponse:
    try:
        return MessageDraftService(db, user.id, session_id).update_draft(message_id, body)
    except DraftNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=_error_body("DRAFT_NOT_FOUND", "草稿不存在"),
        )
    except ConflictError as exc:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=_error_body("DRAFT_CONFLICT", exc.message),
        )
    except SQLAlchemyError:
        logger.exception("草稿保存失败：session_id=%s message_id=%s", session_id, message_id)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("DRAFT_STORE_UNAVAILABLE", "草稿暂时无法保存，请稍后重试"),
        )


@router.post(
    "/chat",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "SSE 事件流；请求体可以是 JSON，也可以是 multipart/form-data。",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        },
        400: {"description": "附件无效"},
        404: {"description": "Agent 会话不存在"},
        409: {"description": "turn_id 状态冲突"},
        503: {"description": "Agent Graph 未初始化"},
    },
)
async def chat(
    request: Request,
    service: ConversationService = Depends(get_conversation_service),
):
    try:
        body, file = await _parse_chat_request(request)
    except (ValidationError, ValueError, json.JSONDecodeError) as exc:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_error_body("AGENT_CHAT_INVALID_REQUEST", _validation_message(exc)),
        )

    attachment = None
    if file is not None:
        try:
            content = await file.read(service.knowledge.MAX_FILE_SIZE + 1)
            attachment = await service.stage_attachment(body.session_id, file.filename or "", content)
        except ValueError as exc:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=_error_body("AGENT_ATTACHMENT_INVALID", str(exc)),
            )
        except NotFoundError:
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content=_error_body("AGENT_SESSION_NOT_FOUND", "Agent 会话不存在"),
            )

    graph = getattr(request.app.state, "agent_graph", None)
    if graph is None:
        await _discard_attachment(service, attachment)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("AGENT_UNAVAILABLE", "Agent Graph 尚未初始化，请稍后重试"),
        )

    try:
        if attachment is None:
            prepared = service.prepare_turn(body.session_id, body.turn_id, body.message)
        else:
            prepared = service.prepare_turn(body.session_id, body.turn_id, body.message, attachment)
        if prepared.replay_response is not None and attachment is not None:
            await _discard_attachment(service, attachment)
    except NotFoundError:
        await _discard_attachment(service, attachment)
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=_error_body("AGENT_SESSION_NOT_FOUND", "Agent 会话不存在"),
        )
    except ConflictError as exc:
        await _discard_attachment(service, attachment)
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=_error_body("AGENT_TURN_CONFLICT", exc.message),
        )
    except SQLAlchemyError:
        await _discard_attachment(service, attachment)
        logger.exception("Agent 用户消息保存失败：session_id=%s", body.session_id)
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
                        logger.warning("跳过未公开的 Agent 事件：%s", event_type)
                        continue
                    yield _sse(event_type, _sanitize_event(event_type, event))
        except Exception:
            logger.exception("SSE 流处理失败：session_id=%s", body.session_id)
            yield _sse("agent_error", {"code": "STREAM_ERROR", "message": "事件流处理失败"})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def _parse_chat_request(request: Request) -> tuple[ChatRequest, UploadFile | None]:
    """兼容无附件 JSON 和带附件 multipart 两种请求。"""
    content_type = request.headers.get("content-type", "").lower()
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        body = ChatRequest.model_validate({
            "session_id": form.get("session_id"),
            "turn_id": form.get("turn_id"),
            "message": form.get("message", ""),
        })
        file = form.get("file")
        if file is not None and not hasattr(file, "read"):
            raise ValueError("附件字段无效")
        if file is None and not body.message.strip():
            raise ValueError("消息和附件不能同时为空")
        return body, file
    body = ChatRequest.model_validate(await request.json())
    if not body.message.strip():
        raise ValueError("消息和附件不能同时为空")
    return body, None


async def _discard_attachment(service: ConversationService, attachment) -> None:
    """兼容无附件测试替身，只有真实附件才调用存储清理。"""
    if attachment is not None and hasattr(service, "discard_attachment"):
        await service.discard_attachment(attachment)


def _validation_message(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        first = exc.errors()[0] if exc.errors() else None
        return str(first.get("msg", "请求参数无效")) if first else "请求参数无效"
    if isinstance(exc, json.JSONDecodeError):
        return "请求体不是有效 JSON"
    return str(exc) or "请求参数无效"


def _sse(event: str, data: Mapping[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(dict(data), ensure_ascii=False)}\n\n"


def _error_body(code: str, message: str) -> dict[str, Any]:
    return {"success": False, "error_code": code, "message": message}


def _sanitize_event(event: str, data: Mapping[str, Any]) -> dict[str, Any]:
    """只转发前端所需字段，避免泄露工具参数和本地存储路径。"""
    if event == "message_delta":
        return {"content": str(data.get("content", ""))}
    if event == "draft_ready":
        return {
            key: data[key]
            for key in ("message_id", "revision", "status", "draft_markdown")
            if key in data
        }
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

import json
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import aclosing
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, UploadFile, status
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.auth import get_current_user
from app.crud.agent import InvalidHistoryCursor
from app.database import get_db
from app.exceptions import ConflictError, ImageAttachmentError, NotFoundError, PdfAttachmentError
from app.exceptions.message import ContextBudgetError
from app.models.auth import User
from app.schemas.chat import (
    ChatRequest,
    DraftConfirmRequest,
    DocumentImportTaskResponse,
    DraftUpdateRequest,
    AgentSessionListResponse,
    HistoryResponse,
    SessionCreateRequest,
    SessionResponse,
)
from app.services.chat_image import chat_image_upload_limit
from app.services.chat_pdf import PdfProviderError, chat_pdf_upload_limit
from app.services.conversation_service import ConversationService
from app.services.document_parsing.attachment import source_type_for_filename, upload_limit
from app.workflows.knowledge_import.schemas.common import ImportSourceType
from app.services.document_import_application_service import DocumentImportApplicationService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["agent"])
_PUBLIC_EVENTS = frozenset({
    "agent_started", "message_delta", "tool_started", "tool_completed",
    "draft_ready", "summary_proposal", "agent_completed", "agent_error",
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


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_session(
    session_id: UUID,
    request: Request,
    service: ConversationService = Depends(get_conversation_service),
):
    checkpointer = getattr(request.app.state, "agent_checkpointer", None)
    if checkpointer is None:
        return JSONResponse(status_code=503, content=_error_body("AGENT_UNAVAILABLE", "会话服务暂不可用，请稍后重试"))
    try:
        await service.delete_session(session_id, checkpointer)
    except NotFoundError as exc:
        return JSONResponse(status_code=404, content=_error_body("AGENT_SESSION_NOT_FOUND", exc.message))
    except ConflictError as exc:
        return JSONResponse(status_code=409, content=_error_body("AGENT_SESSION_CONFLICT", exc.message))
    except Exception as exc:
        logger.error("Agent 会话删除失败：会话=%s，异常类型=%s", session_id, type(exc).__name__)
        return JSONResponse(status_code=503, content=_error_body("AGENT_SESSION_STORE_UNAVAILABLE", "会话删除失败，请稍后重试"))
    return Response(status_code=204)


@router.get("/sessions/{session_id}/messages/{message_id}/image")
async def get_message_image(
    session_id: UUID,
    message_id: UUID,
    service: ConversationService = Depends(get_conversation_service),
):
    try:
        mime, content = await service.get_image(session_id, message_id)
    except (NotFoundError, ImageAttachmentError):
        return JSONResponse(status_code=404, content=_error_body("AGENT_IMAGE_UNAVAILABLE", "图片原件已不可用"))
    except (OSError, SQLAlchemyError) as exc:
        logger.error("读取聊天图片失败：消息=%s，异常类型=%s", message_id, type(exc).__name__)
        return JSONResponse(status_code=503, content=_error_body("AGENT_IMAGE_UNAVAILABLE", "图片暂时无法读取，请稍后重试"))
    return Response(content=content, media_type=mime, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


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


def get_document_import_service(
    request: Request,
    session_id: UUID,
    user: User = Depends(get_current_user),
) -> DocumentImportApplicationService:
    graph = getattr(request.app.state, "document_import_graph", None)
    if graph is None:
        raise RuntimeError("文档导入工作流尚未初始化")
    return DocumentImportApplicationService(graph, user.id, session_id)


@router.post("/sessions/{session_id}/summary-proposals/{proposal_id}/draft", response_model=DocumentImportTaskResponse)
async def generate_summary_draft(proposal_id: UUID, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    return await service.start_from_summary(proposal_id)


@router.get("/sessions/{session_id}/import-tasks/{task_id}", response_model=DocumentImportTaskResponse)
async def get_import_task(task_id: UUID, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    return await service.get(task_id)


@router.patch("/sessions/{session_id}/import-tasks/{task_id}", response_model=DocumentImportTaskResponse)
async def edit_import_task(task_id: UUID, body: DraftUpdateRequest, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    return await service.edit(task_id, body.revision, body.markdown)


@router.post("/sessions/{session_id}/import-tasks/{task_id}/confirm", response_model=DocumentImportTaskResponse)
async def confirm_import_task(task_id: UUID, body: DraftConfirmRequest, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    return await service.confirm(task_id, body.revision)


@router.post("/sessions/{session_id}/import-tasks/{task_id}/cancel", response_model=DocumentImportTaskResponse)
async def cancel_import_task(task_id: UUID, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    return await service.cancel(task_id)


@router.post("/sessions/{session_id}/import-tasks/{task_id}/retry", response_model=DocumentImportTaskResponse)
async def retry_import_task(task_id: UUID, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    return await service.retry(task_id)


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

    graph = getattr(request.app.state, "agent_graph", None)
    if file is None and body.message.strip() == "/compact":
        if graph is None:
            return JSONResponse(status_code=503, content=_error_body("AGENT_UNAVAILABLE", "Agent Graph 尚未初始化，请稍后重试"))
        return _chat_stream(service.stream_compaction(graph, body.session_id), body.session_id)

    attachment = None
    pdf_upload = None
    if file is not None:
        filename = file.filename or ""
        try:
            source_type = source_type_for_filename(filename)
            if source_type == ImportSourceType.IMAGE:
                limit = chat_image_upload_limit()
            elif source_type == ImportSourceType.PDF:
                limit = chat_pdf_upload_limit()
            else:
                limit = upload_limit()
            try:
                content = await file.read(limit + 1)
            finally:
                await file.close()
            if source_type == ImportSourceType.PDF:
                pdf_upload = (filename, content)
            else:
                attachment = await service.stage_attachment(body.session_id, filename, content)
        except (ValueError, ImageAttachmentError) as exc:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=_error_body("AGENT_ATTACHMENT_INVALID", str(exc)),
            )
        except ConflictError as exc:
            return JSONResponse(status_code=409, content=_error_body("AGENT_SESSION_CONFLICT", exc.message))
        except NotFoundError:
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content=_error_body("AGENT_SESSION_NOT_FOUND", "Agent 会话不存在"),
            )

    if graph is None:
        await _discard_attachment(service, attachment)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("AGENT_UNAVAILABLE", "Agent Graph 尚未初始化，请稍后重试"),
        )

    try:
        if pdf_upload is not None:
            prepared = await service.prepare_pdf_turn(body.session_id, body.turn_id, body.message, *pdf_upload)
        elif attachment is None:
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
    except PdfAttachmentError as exc:
        return JSONResponse(status_code=400, content=_error_body("AGENT_ATTACHMENT_INVALID", exc.message))
    except (PdfProviderError, OSError) as exc:
        logger.warning("聊天附件处理失败：%s", type(exc).__name__)
        return JSONResponse(status_code=503, content=_error_body("AGENT_PDF_UNAVAILABLE", "PDF 暂时无法处理，请稍后重试"))
    except SQLAlchemyError:
        await _discard_attachment(service, attachment)
        logger.exception("Agent 用户消息保存失败：session_id=%s", body.session_id)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=_error_body("AGENT_MESSAGE_STORE_UNAVAILABLE", "消息暂时无法保存，请稍后重试"),
        )

    return _chat_stream(service.stream_turn(graph, prepared), body.session_id)


def _chat_stream(events: AsyncIterator[dict], session_id: UUID) -> StreamingResponse:
    async def event_generator() -> AsyncIterator[str]:
        try:
            async with aclosing(events) as stream:
                async for event in stream:
                    event_type = event.get("type")
                    if event_type not in _PUBLIC_EVENTS:
                        logger.warning("跳过未公开的 Agent 事件：%s", event_type)
                        continue
                    yield _sse(event_type, _sanitize_event(event_type, event))
        except Exception:
            logger.exception("SSE 流处理失败：session_id=%s", session_id)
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
    if event == "agent_started" and data.get("message_id"):
        return {"message_id": str(data["message_id"])}
    if event == "message_delta":
        return {"content": str(data.get("content", ""))}
    if event == "summary_proposal":
        return {key: str(data[key]) for key in ("proposal_id", "message_id")}
    if event == "draft_ready":
        return {
            key: data[key]
            for key in ("task_id", "message_id", "revision", "status", "draft_markdown")
            if key in data
        }
    if event == "agent_completed":
        return {"final_response": str(data.get("final_response", ""))}
    if event == "agent_error":
        code = str(data.get("code", "AGENT_ERROR"))
        message = {
            "MESSAGE_PERSISTENCE_ERROR": "回答保存失败，请稍后重试",
            ImageAttachmentError.code: str(data.get("message", "图片原件已不可用")),
            PdfAttachmentError.code: str(data.get("message", "PDF 暂时无法读取")),
            ContextBudgetError.code: ContextBudgetError().message,
            "AGENT_CONTEXT_COMPACTION_FAILED": "上下文压缩失败，请稍后重试",
            "AGENT_SESSION_BUSY": "会话正在处理消息，请稍后重试",
            "AGENT_SESSION_CONFLICT": "会话已删除或正在删除",
        }.get(code, "Agent 执行失败，请稍后重试")
        return {"code": code, "message": message}
    if event == "tool_started":
        return {key: data[key] for key in ("tool", "call_id") if key in data}
    if event == "tool_completed":
        return {key: data[key] for key in ("tool", "call_id", "ok") if key in data}
    return {}

import json
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing
from datetime import datetime, timezone
from urllib.parse import quote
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
from app.models.auth import User
from app.schemas.chat import (
    AgentRunResponse,
    ChatRequest,
    DraftConfirmRequest,
    DocumentImportTaskResponse,
    DraftUpdateRequest,
    AgentSessionListResponse,
    HistoryResponse,
    HistoryMessage,
    SessionCreateRequest,
    SessionResponse,
)
from app.services.chat_image import chat_image_upload_limit
from app.services.chat_pdf import chat_pdf_upload_limit
from app.services.agent_runs import ACTIVE, EVENT_RETENTION, find_run, run_response
from app.services.conversation_service import ConversationService
from app.services.document_parsing.attachment import source_type_for_filename, upload_limit
from app.workflows.knowledge_import.schemas.common import ImportSourceType
from app.services.document_import_application_service import DocumentImportApplicationService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["agent"])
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


@router.get("/sessions/{session_id}/import-tasks/{task_id}/source")
async def get_import_source(task_id: UUID, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    filename, kind, content = await service.read_source(task_id)
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    if kind == ImportSourceType.MARKDOWN:
        return Response(content, media_type="text/plain", headers=headers)
    headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename, safe='')}"
    return Response(content, media_type="application/octet-stream", headers=headers)


@router.patch("/sessions/{session_id}/import-tasks/{task_id}", response_model=DocumentImportTaskResponse)
async def edit_import_task(task_id: UUID, body: DraftUpdateRequest, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    return await service.edit(task_id, body.revision, body.markdown, items=body.items)


@router.post("/sessions/{session_id}/import-tasks/{task_id}/confirm", response_model=DocumentImportTaskResponse)
async def confirm_import_task(task_id: UUID, body: DraftConfirmRequest, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    return await service.confirm(task_id, body.revision)


@router.post("/sessions/{session_id}/import-tasks/{task_id}/cancel", response_model=DocumentImportTaskResponse)
async def cancel_import_task(task_id: UUID, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    return await service.cancel(task_id)


@router.post("/sessions/{session_id}/import-tasks/{task_id}/retry", response_model=DocumentImportTaskResponse)
async def retry_import_task(task_id: UUID, service: DocumentImportApplicationService = Depends(get_document_import_service)):
    return await service.retry(task_id)


@router.post("/chat", status_code=202, response_model=AgentRunResponse)
async def chat(request: Request, service: ConversationService = Depends(get_conversation_service)):
    try:
        body, file = await _parse_chat_request(request)
    except (ValidationError, ValueError) as exc:
        return JSONResponse(status_code=422, content=_error_body("AGENT_CHAT_INVALID_REQUEST", _validation_message(exc)))

    manager = getattr(request.app.state, "agent_runs", None)
    if manager is None:
        if file is not None:
            await file.close()
        return JSONResponse(status_code=503, content=_error_body("AGENT_UNAVAILABLE", "智能体尚未初始化，请稍后重试"))

    upload = None
    if file is not None:
        filename = file.filename or ""
        source_type = source_type_for_filename(filename)
        if source_type == ImportSourceType.IMAGE:
            limit = chat_image_upload_limit()
        elif source_type == ImportSourceType.PDF:
            limit = chat_pdf_upload_limit()
        else:
            limit = upload_limit()
        try:
            upload = (filename, await file.read(limit + 1))
        finally:
            await file.close()

    try:
        return await manager.submit(service, body, upload)
    except (ValueError, ImageAttachmentError, PdfAttachmentError) as exc:
        return JSONResponse(status_code=400, content=_error_body("AGENT_ATTACHMENT_INVALID", str(exc)))
    except NotFoundError:
        return JSONResponse(status_code=404, content=_error_body("AGENT_SESSION_NOT_FOUND", "Agent 会话不存在"))
    except ConflictError as exc:
        code = "AGENT_TURN_CONFLICT" if type(exc) is ConflictError else exc.code
        return JSONResponse(status_code=409, content=_error_body(code, exc.message))
    except (SQLAlchemyError, OSError):
        logger.exception("接收 Agent 任务失败：会话=%s", body.session_id)
        return JSONResponse(status_code=503, content=_error_body("AGENT_MESSAGE_STORE_UNAVAILABLE", "消息暂时无法保存，请稍后重试"))


@router.get("/sessions/{session_id}/messages/{message_id}", response_model=HistoryMessage)
def get_history_message(session_id: UUID, message_id: UUID, service: ConversationService = Depends(get_conversation_service)):
    return service.get_history_message(session_id, message_id)


@router.get("/sessions/{session_id}/run", response_model=AgentRunResponse | None)
def get_latest_run(session_id: UUID, service: ConversationService = Depends(get_conversation_service)):
    service._assert_session(session_id)
    run = find_run(service.db, service.user_id, session_id=session_id)
    return run_response(run) if run is not None else None


@router.get("/runs/{run_id}/events")
async def subscribe_run(
    run_id: UUID, request: Request, after_seq: int = Query(0, ge=0),
    service: ConversationService = Depends(get_conversation_service),
):
    manager = getattr(request.app.state, "agent_runs", None)
    if manager is None:
        return JSONResponse(status_code=503, content=_error_body("AGENT_UNAVAILABLE", "智能体尚未初始化，请稍后重试"))
    run = find_run(service.db, service.user_id, run_id=run_id)
    if run is None:
        raise NotFoundError("执行任务不存在")
    finished_at = run.finished_at
    if finished_at is not None and (finished_at if finished_at.tzinfo else finished_at.replace(tzinfo=timezone.utc)) < datetime.now(timezone.utc) - EVENT_RETENTION:
        return JSONResponse(status_code=410, content=_error_body("AGENT_EVENTS_EXPIRED", "执行事件已过期，可在聊天历史中查看已保存的结果"))
    finished = run.status not in ACTIVE
    if after_seq > run.last_seq:
        return JSONResponse(status_code=409, content=_error_body("AGENT_EVENT_CURSOR_INVALID", "事件游标无效"))
    service.db.rollback()

    async def events() -> AsyncIterator[str]:
        async with aclosing(manager.subscribe(run_id, after_seq, finished=finished)) as stream:
            async for event in stream:
                if event is None:
                    yield ": 心跳\n\n"
                else:
                    data = json.dumps(event.payload, ensure_ascii=False)
                    yield f"id: {event.seq}\nevent: {event.type}\ndata: {data}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-store", "X-Accel-Buffering": "no",
    })


async def _parse_chat_request(request: Request) -> tuple[ChatRequest, UploadFile | None]:
    """兼容无附件 JSON 和带附件 multipart 两种请求。"""
    content_type = request.headers.get("content-type", "").lower()
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        body = ChatRequest.model_validate({
            "session_id": form.get("session_id"),
            "turn_id": form.get("turn_id"),
            "message": form.get("message", ""),
            "retry_run_id": form.get("retry_run_id"),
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


def _validation_message(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        first = exc.errors()[0] if exc.errors() else None
        return str(first.get("msg", "请求参数无效")) if first else "请求参数无效"
    if isinstance(exc, json.JSONDecodeError):
        return "请求体不是有效 JSON"
    return str(exc) or "请求参数无效"


def _error_body(code: str, message: str) -> dict[str, str | bool]:
    return {"success": False, "error_code": code, "message": message}

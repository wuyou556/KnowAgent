"""供 Agent 查询当前会话附件并启动知识导入。"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agent.context import AgentContext
from app.config.base import get_storage_settings
from app.config.document_import import get_document_import_settings
from app.config.models import get_chat_model_settings
from app.database import SessionLocal
from app.exceptions import ConflictError
from app.services.chat_image import image_data_url, read_session_image
from app.services.chat_pdf import ChatPdfFiles, ensure_session_pdf
from app.services.document_import_application_service import DocumentImportApplicationService
from app.services.knowledge_service import LocalFileStorage
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolImage, ToolPdf, ToolPermission, ToolSpec


class ListImportAttachmentsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str | None = Field(default=None, max_length=255, description="按文件名关键词筛选，留空时列出最近的附件。")
    source_type: Literal["markdown", "image", "pdf"] | None = Field(default=None, description="按附件类型筛选；仅允许 markdown、image 或 pdf。")
    page: int | None = Field(default=None, ge=1, description="可选页码。查找全部图片或 PDF 时留空，其他查询默认第一页。")


class ReadChatImageArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_message_id: UUID = Field(description="从附件列表中选定的图片来源消息 ID。")


class ReadChatPdfArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_message_id: UUID = Field(description="从附件列表中选定的 PDF 来源消息 ID。")


class PrepareKnowledgeDraftArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_message_id: UUID = Field(description="从 list_import_attachments 返回结果选出的附件来源消息 ID。")


def list_import_attachments(args: ListImportAttachmentsArgs, context: AgentContext):
    return DocumentImportApplicationService.list_attachments(
        context.user_id, context.session_id, args.filename, source_type=args.source_type, page=args.page,
    )


async def read_chat_image(args: ReadChatImageArgs, context: AgentContext) -> ToolImage:
    storage = LocalFileStorage(get_storage_settings().UPLOAD_DIR)
    with SessionLocal() as db:
        filename, mime, data = await read_session_image(db, storage, context.user_id, context.session_id, args.source_message_id)
    return ToolImage(text=f"已读取图片：{filename}", url=image_data_url(mime, data))


async def read_chat_pdf(args: ReadChatPdfArgs, context: AgentContext) -> ToolPdf:
    storage = LocalFileStorage(get_storage_settings().UPLOAD_DIR)
    with SessionLocal() as db:
        filename, file_id = await ensure_session_pdf(
            db, storage, ChatPdfFiles(), context.user_id, context.session_id, args.source_message_id,
        )
    return ToolPdf(filename=filename, file_id=file_id)


async def prepare_knowledge_draft(args: PrepareKnowledgeDraftArgs, context: AgentContext):
    if context.document_import_graph is None:
        raise RuntimeError("未配置文档导入工作流")
    result = await DocumentImportApplicationService(
        context.document_import_graph, context.user_id, context.session_id,
    ).start(args.source_message_id, **({"run_id": context.run_id, "tool_call_id": context.tool_call_id} if context.run_id else {}))
    if result["status"] != "awaiting_review" or result["draft"] is None:
        raise ConflictError(result["error"] or "当前无法生成草稿")
    return {
        "task_id": str(result["task_id"]),
        "source_message_id": str(result["source_message_id"]),
        "status": result["status"],
        "revision": result["draft"]["revision"],
        "draft_markdown": result["draft"]["markdown"],
    }


def register_import_tools(registry: ToolRegistry):
    registry.register(ToolSpec(
        name="list_import_attachments",
        description=(
            "查询当前会话的附件。查看历史图片用 source_type=image，查看历史 PDF 用 source_type=pdf。"
            "可按文件名筛选。图片和 PDF 查询省略 page 时返回全部候选；分页每页 20 条。只有 can_import 为 true 的附件可整理。"
            "如果多个附件都符合用户指代且无法确定，列出文件名询问用户。"
        ),
        args_schema=ListImportAttachmentsArgs,
        executor=list_import_attachments,
        requires_context=True,
        permission=ToolPermission.READ,
        timeout=10,
        retryable=False,
        display_name="查找会话附件",
    ))
    registry.register(ToolSpec(
        name="read_chat_image",
        description=(
            "读取会话中的一张历史图片。仅在 list_import_attachments 的结果与用户指代能唯一确定目标时调用。"
            "若目标有歧义或用户尚未选择，列出所有图片文件名并等待用户选择，禁止调用此工具。"
        ),
        args_schema=ReadChatImageArgs,
        executor=read_chat_image,
        requires_context=True,
        permission=ToolPermission.READ,
        timeout=40,
        retryable=False,
        display_name="查看会话图片",
    ))
    registry.register(ToolSpec(
        name="read_chat_pdf",
        description=(
            "读取一份历史 PDF。先调用 list_import_attachments 查询 PDF，且用户指代能唯一确定目标时才读取。"
            "目标有歧义时列出候选文件名并等待用户选择。"
        ),
        args_schema=ReadChatPdfArgs,
        executor=read_chat_pdf,
        requires_context=True,
        permission=ToolPermission.READ,
        timeout=get_chat_model_settings().DEEPSEEK_PDF_TIMEOUT_SECONDS * 2 + 10,
        retryable=False,
        display_name="查看会话 PDF",
    ))
    registry.register(ToolSpec(
        name="prepare_knowledge_draft",
        description=(
            "当用户明确要求解析、整理或导入 Markdown、PDF 或图片附件时调用。"
            "先用 list_import_attachments 查找当前会话的附件，根据用户指代选择 source_message_id 并传入。"
            "工具生成待确认草稿，草稿通过界面卡片展示，不能声称已经入库，也不要把正文复制到回答中。"
        ),
        args_schema=PrepareKnowledgeDraftArgs,
        executor=prepare_knowledge_draft,
        requires_context=True,
        permission=ToolPermission.TASK,
        display_name="整理文档草稿",
        timeout=get_document_import_settings().DOCUMENT_IMPORT_TOOL_TIMEOUT_SECONDS,
        retryable=False,
    ))

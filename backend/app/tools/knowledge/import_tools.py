"""供 Agent 查询当前会话附件并启动知识导入。"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agent.context import AgentContext
from app.exceptions import ConflictError
from app.services.document_import_application_service import DocumentImportApplicationService
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec


class ListImportAttachmentsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str | None = Field(default=None, max_length=255, description="按文件名关键词筛选，留空时列出最近的附件。")


class PrepareKnowledgeDraftArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_message_id: UUID = Field(description="从 list_import_attachments 返回结果选出的附件来源消息 ID。")


def list_import_attachments(args: ListImportAttachmentsArgs, context: AgentContext):
    return DocumentImportApplicationService.list_attachments(context.user_id, context.session_id, args.filename)


async def prepare_knowledge_draft(args: PrepareKnowledgeDraftArgs, context: AgentContext):
    if context.document_import_graph is None:
        raise RuntimeError("未配置文档导入工作流")
    result = await DocumentImportApplicationService(
        context.document_import_graph, context.user_id, context.session_id,
    ).start(args.source_message_id)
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
            "用户要求整理或导入聊天附件时，查询当前会话中最近的 Markdown 附件元数据，包含历史轮次。"
            "可按文件名筛选，最多返回 20 条。根据用户指代选择来源消息 ID，只有 can_import 为 true 的附件可整理。"
            "如果多个附件都符合用户指代且无法确定，询问用户要整理哪一份。"
        ),
        args_schema=ListImportAttachmentsArgs,
        executor=list_import_attachments,
        requires_context=True,
        permission=ToolPermission.READ,
        display_name="查找会话附件",
    ))
    registry.register(ToolSpec(
        name="prepare_knowledge_draft",
        description=(
            "当用户明确要求解析、整理或导入 Markdown 附件时调用。"
            "先用 list_import_attachments 查找当前会话的附件，根据用户指代选择 source_message_id 并传入。"
            "工具生成待确认草稿，草稿通过界面卡片展示，不能声称已经入库，也不要把正文复制到回答中。"
        ),
        args_schema=PrepareKnowledgeDraftArgs,
        executor=prepare_knowledge_draft,
        requires_context=True,
        permission=ToolPermission.TASK,
        display_name="整理文档草稿",
    ))

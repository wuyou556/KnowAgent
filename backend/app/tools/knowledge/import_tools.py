"""供 Agent 按当前用户和会话发起知识导入。"""
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from app.database import SessionLocal
from app.services.agent_attachment_service import AgentAttachmentService
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec


class ImportArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attachment_id: UUID = Field(description="当前会话中用户提供的附件标识")


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


def list_attachments(args: EmptyArgs, context):
    with SessionLocal() as db:
        records = AgentAttachmentService(db, context.user_id, context.session_id).list()
        return [{"attachment_id": str(item.id), "filename": item.filename,
                 "imported": item.source_id is not None} for item in records]


def start_import(args: ImportArgs, context):
    with SessionLocal() as db:
        source = AgentAttachmentService(db, context.user_id, context.session_id).start_import(args.attachment_id)
        return {"status": source.parse_status, "message": "已创建解析任务；完成后仍需用户确认才会入库。"}


def register_import_tools(registry: ToolRegistry):
    registry.register(ToolSpec(name="list_chat_attachments", description="查看当前会话中的文件附件。",
        args_schema=EmptyArgs, executor=list_attachments, requires_context=True, display_name="查看聊天附件"))
    registry.register(ToolSpec(name="start_knowledge_import", description="当用户要求将当前会话附件导入知识库时创建解析任务；不会自动确认入库。",
        args_schema=ImportArgs, executor=start_import, requires_context=True, permission=ToolPermission.TASK,
        display_name="创建知识导入任务"))

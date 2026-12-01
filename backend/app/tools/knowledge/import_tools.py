"""供 Agent 按当前消息附件生成知识导入草稿。"""

from pydantic import BaseModel, ConfigDict

from app.database import SessionLocal
from app.services.message_import_service import MessageImportService
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


def prepare_knowledge_draft(args: EmptyArgs, context):
    if context is None:
        raise ValueError("缺少可信的用户上下文")
    with SessionLocal() as db:
        return MessageImportService(db, context).create_draft()


def register_import_tools(registry: ToolRegistry):
    registry.register(ToolSpec(
        name="prepare_knowledge_draft",
        description=(
            "当用户要求解析或整理当前消息中的 Markdown 附件时调用。"
            "工具会读取当前消息绑定的附件，生成 H1 分类、H2 知识点、H3 及以下正文组成的待确认草稿。"
            "草稿会通过界面卡片展示，不能声称已经入库，也不要把草稿正文复制到回答中。"
        ),
        args_schema=EmptyArgs,
        executor=prepare_knowledge_draft,
        requires_context=True,
        permission=ToolPermission.TASK,
        display_name="整理文档草稿",
    ))

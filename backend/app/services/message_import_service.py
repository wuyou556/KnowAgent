"""把当前用户消息的 Markdown 附件转换为可编辑草稿。"""

import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.context import AgentContext
from app.config.base import get_storage_settings
from app.models.agent import AgentMessage, AgentSession
from app.services.knowledge_service import LocalFileStorage

_HEADING = re.compile(r"^( {0,3})(#{1,6})\s+(.+?)\s*$")


class MessageImportService:
    """只读取已验证的当前消息附件，不接受模型传入的路径或消息 ID。"""

    def __init__(self, db: Session, context: AgentContext):
        self.db = db
        self.context = context
        self.storage = LocalFileStorage(get_storage_settings().UPLOAD_DIR)

    def create_draft(self) -> dict[str, object]:
        if self.context.message_id is None or self.context.attachment_object_key is None:
            raise ValueError("当前消息没有可导入的 Markdown 附件")

        message = self.db.execute(
            select(AgentMessage)
            .join(AgentSession, AgentSession.id == AgentMessage.session_id)
            .where(
                AgentMessage.id == self.context.message_id,
                AgentMessage.session_id == self.context.session_id,
                AgentSession.user_id == self.context.user_id,
                AgentMessage.role == "user",
            )
        ).scalar_one_or_none()
        attachment = next((item for item in (message.attachments or []) if item.get("object_key") == self.context.attachment_object_key), None) if message is not None else None
        if attachment is None:
            raise ValueError("当前消息附件不存在")

        raw = self.storage._path(attachment["object_key"]).read_bytes()
        text = raw.decode("utf-8")
        draft = self._to_draft(text)
        return {
            "status": "awaiting_review",
            "revision": 1,
            "filename": attachment["filename"],
            "draft_markdown": draft,
        }

    @staticmethod
    def _to_draft(markdown: str) -> str:
        """规范化标题层级，保证草稿满足 H1 分类、H2 知识点的约定。"""
        lines = markdown.splitlines()
        has_h1 = any(_HEADING.match(line) and len(_HEADING.match(line).group(2)) == 1 for line in lines)
        has_h2 = any(_HEADING.match(line) and len(_HEADING.match(line).group(2)) == 2 for line in lines)
        if not markdown.strip():
            raise ValueError("附件内容为空")
        if has_h1 and has_h2:
            return markdown.strip() + "\n"

        if has_h2:
            return "# 待确认分类\n\n" + markdown.strip() + "\n"

        body = markdown.strip()
        return "# 待确认分类\n\n## 未命名知识点\n\n" + body + "\n"

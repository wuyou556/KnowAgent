"""在会话附件目录中保存和分页回读外置的文本工具结果。"""

import asyncio
import json
from hashlib import sha256
from uuid import NAMESPACE_URL, UUID, uuid5

from langchain_core.messages import ToolMessage

from app.agent.context import AgentContext
from app.config.base import get_storage_settings
from app.exceptions import NotFoundError
from app.services.chat_image import session_attachment_prefix
from app.services.knowledge_service import LocalFileStorage


class ContextResultStore:
    def __init__(self, context: AgentContext):
        self.prefix = session_attachment_prefix(context.user_id, context.session_id)
        self.storage = LocalFileStorage(get_storage_settings().UPLOAD_DIR)

    def _key(self, reference: UUID) -> str:
        return f"{self.prefix}/context-{reference}.txt"

    async def save(self, message: ToolMessage, turn_start_id: str) -> UUID:
        data = message.text.encode("utf-8")
        reference = uuid5(NAMESPACE_URL, f"{self.prefix}/{message.id}/{sha256(data).hexdigest()}")
        source = json.dumps({
            "message_id": message.id,
            "turn_start_id": turn_start_id,
            "tool_call_id": message.tool_call_id,
            "tool": message.name,
        }, ensure_ascii=False).encode("utf-8")
        await self.storage.save_atomic(self._key(reference), source + b"\n" + data)
        return reference

    async def read(self, reference: UUID, offset: int, size: int) -> dict:
        def read_page() -> dict:
            with self.storage.open_text(self._key(reference)) as file:
                source = json.loads(file.readline())
                remaining = offset
                while remaining:
                    skipped = file.read(min(remaining, 8192))
                    if not skipped:
                        break
                    remaining -= len(skipped)
                text = file.read(size + 1)
            return {
                "引用": str(reference), "工具": source["tool"], "正文": text[:size],
                "下一位置": offset + size if len(text) > size else None,
            }

        try:
            return await asyncio.to_thread(read_page)
        except FileNotFoundError:
            raise NotFoundError("当前会话中找不到该外置结果") from None

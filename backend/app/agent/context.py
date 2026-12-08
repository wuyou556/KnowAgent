"""由服务端构造的单次智能体运行上下文。"""
from dataclasses import dataclass
from uuid import UUID


ATTACHMENT_INLINE_LIMIT = 20 * 1024


@dataclass(frozen=True)
class AgentContext:
    user_id: UUID
    session_id: UUID
    message_id: UUID | None = None

    # 当前消息附件由服务端绑定，工具不得从模型参数中接收路径。
    attachment_name: str | None = None
    attachment_object_key: str | None = None
    document_import_graph: object | None = None
    attachment_size: int | None = None
    attachment_text: str | None = None

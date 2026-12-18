"""由服务端构造的单次智能体运行上下文。"""
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import UUID


if TYPE_CHECKING:
    from app.crud.conversation_summary import SummaryBatch


ATTACHMENT_INLINE_LIMIT = 20 * 1024


@dataclass(frozen=True)
class AgentContext:
    user_id: UUID
    session_id: UUID
    message_id: UUID | None = None

    # 当前消息附件由服务端绑定，工具不得从模型参数中接收路径。
    attachment_name: str | None = None
    attachment_source_type: str | None = None
    attachment_object_key: str | None = None
    document_import_graph: object | None = None
    attachment_size: int | None = None
    attachment_text: str | None = None
    attachment_image_url: str | None = field(default=None, repr=False)
    attachment_pdf_id: str | None = field(default=None, repr=False)
    load_summary_batch: Callable[[], "SummaryBatch"] | None = field(default=None, repr=False)
    history_pdf_files: dict[str, tuple[str, str]] = field(default_factory=dict, repr=False)
    history_image_urls: dict[str, str] = field(default_factory=dict, repr=False)
    compact_requested: bool = False
    run_id: UUID | None = None
    tool_call_id: str | None = None

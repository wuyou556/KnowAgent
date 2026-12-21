from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.import_review import ImportItemEdit, ImportReviewItem


class SessionCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)

    @field_validator("title")
    @classmethod
    def reject_blank_title(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("标题不能为空白字符串")
        return value


class SessionResponse(BaseModel):
    session_id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class AgentSessionListItem(SessionResponse):
    last_message_preview: str | None
    last_message_at: datetime | None


class AgentSessionListResponse(BaseModel):
    items: list[AgentSessionListItem]
    total: int
    page: int
    page_size: int


class ChatRequest(BaseModel):
    session_id: UUID
    turn_id: UUID
    message: str = Field(default="", max_length=8000)
    retry_run_id: UUID | None = None


class MessageAttachment(BaseModel):
    """历史消息中可公开给前端的附件信息。"""

    filename: str
    size: int = Field(gt=0)


class MessageDraft(BaseModel):
    """历史消息中可编辑的草稿卡片。"""

    task_id: UUID
    markdown: str
    revision: int = Field(ge=1)
    status: Literal["awaiting_review", "importing", "completed", "failed", "cancelled"]
    error: str | None
    confirmed_revision: int | None = Field(default=None, ge=1)
    review_items: list[ImportReviewItem] | None = None


class MessageTextPart(BaseModel):
    type: Literal["text"]
    text: str


class MessageImagePart(BaseModel):
    type: Literal["image"]
    attachment_id: UUID


class SummaryProposal(BaseModel):
    proposal_id: UUID


class HistoryMessage(BaseModel):
    message_id: UUID
    turn_id: UUID
    role: Literal["user", "assistant"]
    content: str
    content_parts: list[Annotated[MessageTextPart | MessageImagePart, Field(discriminator="type")]] | None = None
    created_at: datetime
    attachment: MessageAttachment | None = None
    draft: MessageDraft | None = None
    summary_proposal: SummaryProposal | None = None


class HistoryResponse(BaseModel):
    session_id: UUID
    title: str | None
    has_more: bool
    next_cursor: UUID | None
    created_at: datetime
    updated_at: datetime
    messages: list[HistoryMessage]


class DraftUpdateRequest(BaseModel):
    """保存用户编辑后的草稿内容。revision 必须是当前版本。"""

    markdown: str | None = Field(default=None, min_length=1, max_length=2_000_000)
    items: list[ImportItemEdit] | None = None
    revision: int = Field(ge=1)

    @field_validator("markdown")
    @classmethod
    def reject_blank_markdown(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("草稿内容不能为空")
        return value

    @model_validator(mode="after")
    def validate_edit(self):
        if (self.markdown is None) == (self.items is None):
            raise ValueError("请提供 Markdown 或逐项审核内容")
        return self


class DocumentImportTaskResponse(BaseModel):
    task_id: UUID
    source_message_id: UUID
    status: Literal["parsing", "awaiting_review", "importing", "completed", "failed", "cancelled"]
    draft: MessageDraft | None
    error: str | None = None


class DraftConfirmRequest(BaseModel):
    """确认当前版本的消息草稿并写入知识库。"""

    revision: int = Field(ge=1)


class AgentRunResponse(BaseModel):
    run_id: UUID
    turn_id: UUID
    message_id: UUID | None
    is_compaction: bool
    status: Literal["queued", "running", "succeeded", "failed", "interrupted"]
    last_seq: int

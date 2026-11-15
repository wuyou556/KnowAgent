from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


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
    message: str = Field(min_length=1, max_length=8000)

    @field_validator("message")
    @classmethod
    def reject_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("不能为空白字符串")
        return value


class HistoryMessage(BaseModel):
    message_id: UUID
    turn_id: UUID
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


class HistoryResponse(BaseModel):
    session_id: UUID
    title: str | None
    has_more: bool
    next_cursor: UUID | None
    created_at: datetime
    updated_at: datetime
    messages: list[HistoryMessage]

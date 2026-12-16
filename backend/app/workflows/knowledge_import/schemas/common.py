from enum import StrEnum
from uuid import UUID

from typing import Literal

from pydantic import BaseModel, Field, model_validator

class ImportSourceType(StrEnum):
    MARKDOWN = "markdown"
    IMAGE = "image"
    PDF = "pdf"
    CONVERSATION = "conversation"

class ImportSourceStatus(StrEnum):
    PENDING = "pending"
    VALIDATING = "validating"
    LOADING = "loading"
    PARSING = "parsing"
    BUILDING_DRAFT = "building_draft"
    AWAITING_REVIEW = "awaiting_review"
    FAILED = "failed"
    CANCELLED = "cancelled"
    IMPORTING = "importing"
    COMPLETED = "completed"

class SourceMetadata(BaseModel):
    filename: str
    object_key: str
    content_type: ImportSourceType
    file_size: int
    content_hash: str | None = None

class KnowledgeImportInput(BaseModel):
    user_id: UUID
    session_id: UUID
    source_message_id: UUID
    source_type: ImportSourceType
    source_attachment_id: UUID | None = None
    summary_proposal_id: UUID | None = None
    task_id: UUID | None = None

    @model_validator(mode="after")
    def validate_source(self):
        if self.source_type == ImportSourceType.CONVERSATION:
            if self.summary_proposal_id is None or self.source_attachment_id is not None or self.task_id is None:
                raise ValueError("会话导入需要总结提议和任务，不接受附件")
        elif self.summary_proposal_id is not None:
            raise ValueError("附件导入不接受总结提议")
        return self


class ImportFeedback(BaseModel):
    """用户对导入任务的恢复操作。"""

    action: Literal["edit", "confirm", "cancel", "retry"]
    revision: int | None = Field(default=None, ge=1)
    markdown: str | None = Field(default=None, min_length=1, max_length=2_000_000)

    @model_validator(mode="after")
    def validate_payload(self):
        if self.action in {"edit", "confirm"} and self.revision is None:
            raise ValueError("该操作需要提供草稿版本")
        if self.action == "edit" and not self.markdown:
            raise ValueError("编辑操作需要提供 Markdown 草稿")
        if self.action != "edit" and self.markdown is not None:
            raise ValueError("当前操作不接受 Markdown 草稿")
        return self

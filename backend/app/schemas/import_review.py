"""附件草稿的逐项审核数据。"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ReviewAction = Literal["add", "merge", "skip", "review"]


class ImportCandidate(BaseModel):
    id: UUID
    title: str
    content: str
    version: str | None


class ImportItemEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(ge=1)
    action: ReviewAction
    target_id: UUID | None = None
    category: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(max_length=2_000_000)


class ImportReviewItem(ImportItemEdit):
    source_category: str
    source_title: str
    source_content: str
    candidates: list[ImportCandidate] = Field(default_factory=list)
    reason: str | None = None

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class KnowledgePointDraft(BaseModel):
    """LLM generated complete Markdown for one knowledge point."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1)

    @field_validator("title", "content")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("content cannot be empty")
        return value


class CategoryDraft(BaseModel):
    """Category and its direct knowledge points."""

    model_config = ConfigDict(extra="forbid")

    category_id: UUID | None
    title: str = Field(..., min_length=1, max_length=200)
    knowledge_points: list[KnowledgePointDraft] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("category title cannot be empty")
        return value


class ParsedKnowledge(BaseModel):
    """LLM parse result and source-confirmation payload."""

    model_config = ConfigDict(extra="forbid")

    categories: list[CategoryDraft] = Field(default_factory=list)


LLM_KnowledgePoint = KnowledgePointDraft
LLM_Category = CategoryDraft
LLM_ParsedKnowledge = ParsedKnowledge

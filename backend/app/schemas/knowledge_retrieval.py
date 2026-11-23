from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class KnowledgePointInfo(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        from_attributes=True,
    )

    id: UUID
    title: str
    full_title: str

class CategoryInfo(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        from_attributes=True,
    )
    
    id: UUID
    title: str


class RetrieveKnowledgeItem(BaseModel):
    chunk_id: UUID
    chunk_index: int = Field(ge=0)
    chunk_count: int = Field(ge=1)
    similarity: float = Field(ge=-1.0, le=1.0)

    content: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=2000,
        ),
    ]

    knowledge_point: KnowledgePointInfo
    category: CategoryInfo
    

class RetrieveKnowledgeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RetrieveKnowledgeItem] = Field(default_factory=list)
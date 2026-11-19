from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class KnowledgeSourceSummary(BaseModel):
    id: UUID
    name: str


class KnowledgePointTreeItem(BaseModel):
    id: UUID
    title: str
    node_type: str
    full_title: str
    object_key: str


class CategoryTreeItem(BaseModel):
    id: UUID
    title: str
    node_type: str
    full_title: str
    source: KnowledgeSourceSummary | None
    knowledge_points: list[KnowledgePointTreeItem]


class KnowledgeTreeResponse(BaseModel):
    categories: list[CategoryTreeItem]


class KnowledgePointSearchItem(BaseModel):
    id: UUID
    name: str
    full_title: str


class KnowledgePointSearchResult(BaseModel):
    items: list[KnowledgePointSearchItem]


class KnowledgePointContentResult(BaseModel):
    id: UUID
    name: str
    full_title: str
    node_type: str
    content: str | None
    object_key: str | None


class KnowledgePointSummary(BaseModel):
    id: UUID
    name: str
    full_title: str
    node_type: str


class RelatedKnowledgeResult(BaseModel):
    knowledge_point: KnowledgePointSummary
    parent: KnowledgePointSummary | None
    children: list[KnowledgePointSummary]
    siblings: list[KnowledgePointSummary]


class KnowledgePointCategorySummary(BaseModel):
    id: UUID
    title: str


class KnowledgePointDetailResult(BaseModel):
    id: UUID
    title: str
    node_type: str
    full_title: str
    category: KnowledgePointCategorySummary
    source: KnowledgeSourceSummary | None
    content: str
    content_titles: list[dict]
    object_key: str
    created_at: datetime
    updated_at: datetime

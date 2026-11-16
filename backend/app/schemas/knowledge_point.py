from uuid import UUID

from pydantic import BaseModel, Field


class KnowledgePointNode(BaseModel):
    """递归知识点节点（读侧，仅标题，不含 content）。"""
    id: UUID
    title: str
    full_title: str
    level: int
    children: list["KnowledgePointNode"] = Field(default_factory=list)


class SourceTree(BaseModel):
    """单个 source（文件）下的知识点树。"""
    source_id: UUID
    source_name: str
    points: list[KnowledgePointNode]          # 该文件的 L1 列表


class SourceTreeResponse(BaseModel):
    """按 source 分区：顶层是文件，每个文件下挂知识点树。"""
    sources: list[SourceTree]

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
    level: int
    content: str | None


class KnowledgePointSummary(BaseModel):
    id: UUID
    name: str
    full_title: str
    level: int


class RelatedKnowledgeResult(BaseModel):
    knowledge_point: KnowledgePointSummary
    parent: KnowledgePointSummary | None
    children: list[KnowledgePointSummary]
    siblings: list[KnowledgePointSummary]

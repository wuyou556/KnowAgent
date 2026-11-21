"""知识领域的智能体工具。"""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.database import SessionLocal
from app.services.knowledge_service import KnowledgeService
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec


class SearchKnowledgePointsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keyword: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    ]


class KnowledgePointIdArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    knowledge_point_id: UUID = Field(description="知识点 ID")


class KnowledgeContentArgs(KnowledgePointIdArgs):
    chapter_keys: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = Field(
        min_length=1, description="从目录获得的章节键，按给定顺序返回；前言使用 preamble"
    )


def search_knowledge_points(args: SearchKnowledgePointsArgs):
    with SessionLocal() as db:
        return KnowledgeService(db).search_knowledge_points(args.keyword)


def make_search_knowledge_points_tool() -> ToolSpec:
    return ToolSpec(
        name="search_knowledge_points",
        description="按名称关键词搜索知识点，返回 ID、名称、路径；不返回分类。",
        args_schema=SearchKnowledgePointsArgs,
        executor=search_knowledge_points,
        permission=ToolPermission.READ,
        display_name="搜索知识点",
    )


def get_knowledge_outline(args: KnowledgePointIdArgs):
    with SessionLocal() as db:
        return KnowledgeService(db).get_knowledge_outline(args.knowledge_point_id)


def make_get_knowledge_outline_tool() -> ToolSpec:
    return ToolSpec(
        name="get_knowledge_outline",
        description="根据知识点 ID 获取章节目录及 chapter_key；前言使用 preamble。先用此工具选择需要的章节。",
        args_schema=KnowledgePointIdArgs,
        executor=get_knowledge_outline,
        permission=ToolPermission.READ,
        display_name="读取知识点目录",
    )


def get_knowledge_content(args: KnowledgeContentArgs):
    with SessionLocal() as db:
        return KnowledgeService(db).get_knowledge_content(args.knowledge_point_id, args.chapter_keys)


def make_get_knowledge_content_tool() -> ToolSpec:
    return ToolSpec(
        name="get_knowledge_content",
        description="按目录中的 chapter_key 读取指定章节原始 Markdown；父章节不包含子章节。",
        args_schema=KnowledgeContentArgs,
        executor=get_knowledge_content,
        permission=ToolPermission.READ,
        display_name="读取知识点章节",
    )


def register_knowledge_tools(registry: ToolRegistry) -> None:
    """将知识工具注册到共享工具注册表。"""
    registry.register(make_search_knowledge_points_tool())
    registry.register(make_get_knowledge_content_tool())
    registry.register(make_get_knowledge_outline_tool())

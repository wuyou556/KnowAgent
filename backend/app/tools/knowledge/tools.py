"""Knowledge-domain Agent tools."""

import logging
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.services.knowledge_service import KnowledgeService
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec

logger = logging.getLogger(__name__)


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
    try:
        with SessionLocal() as db:
            return KnowledgeService(db).search_knowledge_points(args.keyword)
    except SQLAlchemyError:
        logger.exception("知识点搜索数据库查询失败")
        raise RuntimeError("知识点搜索暂时不可用，请稍后重试") from None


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
    try:
        with SessionLocal() as db:
            return KnowledgeService(db).get_knowledge_outline(args.knowledge_point_id)
    except SQLAlchemyError:
        logger.exception("知识点目录查询数据库查询失败")
        raise RuntimeError("知识点目录暂时不可用，请稍后重试") from None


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
    try:
        with SessionLocal() as db:
            return KnowledgeService(db).get_knowledge_content(args.knowledge_point_id, args.chapter_keys)
    except SQLAlchemyError:
        logger.exception("知识点内容查询数据库查询失败")
        raise RuntimeError("知识点内容暂时不可用，请稍后重试") from None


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
    """Register all knowledge-domain tools in the shared application registry."""
    registry.register(make_search_knowledge_points_tool())
    registry.register(make_get_knowledge_content_tool())
    registry.register(make_get_knowledge_outline_tool())

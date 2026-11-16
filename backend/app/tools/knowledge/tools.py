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
        description="根据关键词搜索知识点名称，返回 ID、名称和完整层级路径。",
        args_schema=SearchKnowledgePointsArgs,
        executor=search_knowledge_points,
        permission=ToolPermission.READ,
        display_name="搜索知识点",
    )


def get_knowledge_content(args: KnowledgePointIdArgs):
    try:
        with SessionLocal() as db:
            return KnowledgeService(db).get_knowledge_content(args.knowledge_point_id)
    except SQLAlchemyError:
        logger.exception("知识点内容查询数据库查询失败")
        raise RuntimeError("知识点内容暂时不可用，请稍后重试") from None


def make_get_knowledge_content_tool() -> ToolSpec:
    return ToolSpec(
        name="get_knowledge_content",
        description="根据知识点 ID 精确读取知识点的详细讲解内容和层级信息。",
        args_schema=KnowledgePointIdArgs,
        executor=get_knowledge_content,
        permission=ToolPermission.READ,
        display_name="读取知识点内容",
    )


def get_related_knowledge(args: KnowledgePointIdArgs):
    try:
        with SessionLocal() as db:
            return KnowledgeService(db).get_related_knowledge(args.knowledge_point_id)
    except SQLAlchemyError:
        logger.exception("关联知识点查询数据库查询失败")
        raise RuntimeError("关联知识点暂时不可用，请稍后重试") from None


def make_get_related_knowledge_tool() -> ToolSpec:
    return ToolSpec(
        name="get_related_knowledge",
        description="根据知识点 ID 获取父级、子级和兄弟知识点结构。",
        args_schema=KnowledgePointIdArgs,
        executor=get_related_knowledge,
        permission=ToolPermission.READ,
        display_name="读取关联知识点",
    )


def register_knowledge_tools(registry: ToolRegistry) -> None:
    """Register all knowledge-domain tools in the shared application registry."""
    registry.register(make_search_knowledge_points_tool())
    registry.register(make_get_knowledge_content_tool())
    registry.register(make_get_related_knowledge_tool())

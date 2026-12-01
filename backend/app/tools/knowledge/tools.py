"""知识领域的智能体工具。"""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.database import SessionLocal
from app.services.knowledge_service import KnowledgeService
from app.services.knowledge_retrieval_service import KnowledgeRetrievalService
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


class EmptyKnowledgeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RetrieveKnowledgeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    queries: list[Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
    ]] = Field(min_length=1)

    top_k: int = Field(
        default=5,
        ge=1,
        le=10,
        description="返回的最小知识单元数量",
    )

    category: UUID | None = Field(
        default=None,
        description="分类节点 ID；为空时检索全部分类",
    )



def list_knowledge_outline(args: EmptyKnowledgeArgs, context):
    with SessionLocal() as db:
        return KnowledgeService(db, context.user_id).get_category_tree().model_dump(mode="json")


def make_list_knowledge_outline_tool() -> ToolSpec:
    return ToolSpec(
        name="list_knowledge_outline",
        description="获取当前用户知识库的分类和知识点标题结构。整理聊天附件前优先调用，用于推荐归属分类。",
        args_schema=EmptyKnowledgeArgs,
        executor=list_knowledge_outline,
        permission=ToolPermission.READ,
        requires_context=True,
        display_name="读取知识库结构",
    )


def search_knowledge_points(args: SearchKnowledgePointsArgs, context):
    with SessionLocal() as db:
        return KnowledgeService(db, context.user_id).search_knowledge_points(args.keyword)


def make_search_knowledge_points_tool() -> ToolSpec:
    return ToolSpec(
        name="search_knowledge_points",
        description="按名称关键词搜索知识点，返回 ID、名称、路径；不返回分类。",
        args_schema=SearchKnowledgePointsArgs,
        executor=search_knowledge_points,
        permission=ToolPermission.READ,
        requires_context=True,
        display_name="搜索知识点",
    )


def get_knowledge_outline(args: KnowledgePointIdArgs, context):
    with SessionLocal() as db:
        return KnowledgeService(db, context.user_id).get_knowledge_outline(args.knowledge_point_id)


def make_get_knowledge_outline_tool() -> ToolSpec:
    return ToolSpec(
        name="get_knowledge_outline",
        description="根据知识点 ID 获取章节目录及 chapter_key；前言使用 preamble。先用此工具选择需要的章节。",
        args_schema=KnowledgePointIdArgs,
        executor=get_knowledge_outline,
        permission=ToolPermission.READ,
        requires_context=True,
        display_name="读取知识点目录",
    )


def get_knowledge_content(args: KnowledgeContentArgs, context):
    with SessionLocal() as db:
        return KnowledgeService(db, context.user_id).get_knowledge_content(args.knowledge_point_id, args.chapter_keys)


def make_get_knowledge_content_tool() -> ToolSpec:
    return ToolSpec(
        name="get_knowledge_content",
        description="按目录中的 chapter_key 读取指定章节原始 Markdown；父章节不包含子章节。",
        args_schema=KnowledgeContentArgs,
        executor=get_knowledge_content,
        permission=ToolPermission.READ,
        requires_context=True,
        display_name="读取知识点章节",
    )

async def retrieve_knowledge(args: RetrieveKnowledgeArgs, context):
    with SessionLocal() as db:
        return await KnowledgeRetrievalService(db, context.user_id).retrieve(
            args.queries, args.category, args.top_k
        )

def make_retrieve_knowledge_tool() -> ToolSpec:
    return ToolSpec(
        name="retrieve_knowledge",
        description=(
            "根据一个或多个检索 Query，在知识库中进行语义向量检索。"
            "当回答用户问题需要知识库中的额外知识支持时，可以调用此工具。"
            "工具会合并多 Query 的召回结果，按相似度去重排序，"
            "返回 Top-K 相关知识切片及其所属知识点信息。"
        ),
        args_schema=RetrieveKnowledgeArgs,
        executor=retrieve_knowledge,
        permission=ToolPermission.READ,
        requires_context=True,
        display_name="向量召回知识点"
    )



def register_knowledge_tools(registry: ToolRegistry) -> None:
    """将知识工具注册到共享工具注册表。"""
    registry.register(make_list_knowledge_outline_tool())
    registry.register(make_retrieve_knowledge_tool())
    registry.register(make_search_knowledge_points_tool())
    registry.register(make_get_knowledge_content_tool())
    registry.register(make_get_knowledge_outline_tool())

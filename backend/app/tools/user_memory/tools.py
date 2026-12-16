"""读取单用户习惯记忆摘要的智能体工具。"""

from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict

from app.database import SessionLocal
from app.services.user_memory_service import (
    CATEGORY_LABELS,
    MAX_CATEGORY_SUMMARIES,
    MAX_CONTEXT_SUMMARIES,
    UserMemoryService,
)
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec


class NoArgs(BaseModel):
    """无参数工具的空 schema。"""

    model_config = ConfigDict(extra="forbid")


CategoryName = Literal[
    "explanation_preference",
    "content_preference",
    "interaction_preference",
    "learning_habit",
    "agent_usage_preference",
]

# 工具参数与服务类别不一致时明确报错。
if set(get_args(CategoryName)) != set(CATEGORY_LABELS):
    raise RuntimeError("用户记忆工具类别与服务类别定义不一致")


class CategoryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_name: CategoryName


def get_user_context(args: NoArgs, context) -> dict:
    with SessionLocal() as db:
        return UserMemoryService(db, context.user_id).get_context()


def make_get_user_context_tool() -> ToolSpec:
    return ToolSpec(
        name="get_user_context",
        description=(
            f"获取用户习惯记忆摘要，按类别分组，最多返回 {MAX_CONTEXT_SUMMARIES} 条；"
            "只返回摘要，不读取完整记忆内容。仅在回答明确涉及用户个性化偏好且摘要确有帮助时调用；常规知识问答不要读取。"
        ),
        args_schema=NoArgs,
        executor=get_user_context,
        permission=ToolPermission.READ,
        requires_context=True,
        timeout=10,
        retryable=False,
        display_name="获取用户习惯摘要",
    )


def get_user_context_category(args: CategoryArgs, context) -> dict:
    with SessionLocal() as db:
        return UserMemoryService(db, context.user_id).get_context_category(args.category_name)


def make_get_user_context_category_tool() -> ToolSpec:
    return ToolSpec(
        name="get_user_context_category",
        description=(
            f"按分类获取用户习惯记忆摘要，最多返回 {MAX_CATEGORY_SUMMARIES} 条；"
            "只返回摘要，不读取完整记忆内容。仅在回答明确涉及用户个性化偏好且摘要确有帮助时调用；常规知识问答不要读取。"
        ),
        args_schema=CategoryArgs,
        executor=get_user_context_category,
        permission=ToolPermission.READ,
        requires_context=True,
        timeout=10,
        retryable=False,
        display_name="按分类获取用户习惯摘要",
    )


def register_user_memory_tools(registry: ToolRegistry) -> None:
    """将只读用户记忆工具注册到共享工具注册表。"""
    registry.register(make_get_user_context_tool())
    registry.register(make_get_user_context_category_tool())

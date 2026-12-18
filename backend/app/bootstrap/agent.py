"""Main Agent runtime assembly."""

from langgraph.checkpoint.base import BaseCheckpointSaver
from pathlib import Path

from app.agent.graph import build_graph
from app.agent.skills.manager import SkillManager
from app.agent.skills.registry import SkillsRegistry
from app.config.agent import get_agent_settings
from app.llm.client import create_chat_model
from app.tools.context_results import register_context_tools
from app.tools.knowledge.tools import register_knowledge_tools
from app.tools.knowledge.advanced_tools import register_advanced_knowledge_tools
from app.tools.knowledge.import_tools import register_import_tools
from app.tools.knowledge.summary_tools import register_summary_tool
from app.tools.registry import ToolRegistry
from app.tools.skills.tools import register_skill_tools
from app.tools.user_memory.tools import register_user_memory_tools


def register_all_tools(registry: ToolRegistry, skill_manager: SkillManager) -> None:
    """注册主智能体使用的全部工具。"""
    register_knowledge_tools(registry)
    register_advanced_knowledge_tools(registry)
    register_import_tools(registry)
    register_summary_tool(registry)
    register_user_memory_tools(registry)
    register_skill_tools(registry, skill_manager)
    register_context_tools(registry)


def build_agent_runtime(checkpointer: BaseCheckpointSaver):
    """Create the Main Agent Graph with all application tools registered."""
    registry = ToolRegistry()
    skills_dir = Path(get_agent_settings().SKILLS_DIR)
    skill_manager = SkillManager(skills_dir, SkillsRegistry.discover(skills_dir))
    register_all_tools(registry, skill_manager)

    return build_graph(
        create_chat_model(),
        registry=registry,
        checkpointer=checkpointer,
        skill_manager=skill_manager,
    )

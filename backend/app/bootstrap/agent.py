"""Main Agent runtime assembly."""

from langgraph.checkpoint.base import BaseCheckpointSaver
from pathlib import Path

from app.agent.graph import build_graph
from app.agent.skills.manager import SkillManager
from app.agent.skills.registry import SkillsRegistry
from app.config.agent import get_agent_settings
from app.llm.client import create_chat_model
from app.tools.knowledge.tools import register_knowledge_tools
from app.tools.knowledge.import_tools import register_import_tools
from app.tools.registry import ToolRegistry
from app.tools.skills.tools import register_skill_tools
from app.tools.user_memory.tools import register_user_memory_tools


def build_agent_runtime(checkpointer: BaseCheckpointSaver):
    """Create the Main Agent Graph with all application tools registered."""
    registry = ToolRegistry()
    skills_dir = Path(get_agent_settings().SKILLS_DIR)
    skill_manager = SkillManager(skills_dir, SkillsRegistry.discover(skills_dir))
    register_knowledge_tools(registry)
    register_import_tools(registry)
    register_user_memory_tools(registry)
    register_skill_tools(registry, skill_manager)

    return build_graph(
        create_chat_model(),
        registry=registry,
        checkpointer=checkpointer,
        skill_manager=skill_manager,
    )

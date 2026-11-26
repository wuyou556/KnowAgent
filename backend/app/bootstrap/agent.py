"""Main Agent runtime assembly."""

from langgraph.checkpoint.base import BaseCheckpointSaver

from app.agent.graph import build_graph
from app.llm.client import create_chat_model
from app.tools.knowledge.tools import register_knowledge_tools
from app.tools.knowledge.import_tools import register_import_tools
from app.tools.registry import ToolRegistry
from app.tools.user_memory.tools import register_user_memory_tools


def build_agent_runtime(checkpointer: BaseCheckpointSaver):
    """Create the Main Agent Graph with all application tools registered."""
    registry = ToolRegistry()
    register_knowledge_tools(registry)
    register_import_tools(registry)
    register_user_memory_tools(registry)

    return build_graph(
        create_chat_model(),
        registry=registry,
        checkpointer=checkpointer,
    )

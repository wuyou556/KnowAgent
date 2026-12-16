"""确保开发者工具手册覆盖主 Agent 的实际工具注册。"""

import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.agent.skills.manager import SkillManager
from app.agent.skills.registry import SkillsRegistry
from app.bootstrap.agent import register_all_tools
from app.tools.knowledge.import_tools import ListImportAttachmentsArgs
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission


def build_registry():
    registry = ToolRegistry()
    skills_dir = Path(__file__).resolve().parents[3] / "skills"
    manager = SkillManager(skills_dir, SkillsRegistry.discover(skills_dir))
    register_all_tools(registry, manager)
    return registry


def test_tool_documentation_matches_all_registered_tools():
    registry = build_registry()
    manual = (Path(__file__).resolve().parents[3] / "TOOLS.md").read_text(encoding="utf-8-sig")
    documented = set(re.findall(r"^\| `([a-z][a-z0-9_]+)` \|", manual, re.MULTILINE))
    assert documented == set(registry.names())
    assert len(registry.names()) == 16


def test_every_main_agent_tool_has_an_explicit_complete_contract():
    registry = build_registry()
    for name in registry.names():
        tool = registry.get(name)
        assert tool.description.strip(), name
        assert tool.display_name.strip(), name
        assert isinstance(tool.permission, ToolPermission), name
        assert isinstance(tool.requires_context, bool), name
        assert tool.timeout > 0, name
        assert isinstance(tool.retryable, bool), name
        assert tool.args_schema.model_config.get("extra") == "forbid", name


def test_summary_and_import_tasks_are_serialized_and_quiz_is_read_only():
    registry = build_registry()
    assert registry.get("summarize_conversation").permission == ToolPermission.TASK
    assert registry.get("prepare_knowledge_draft").permission == ToolPermission.TASK
    assert registry.get("create_practice_questions").permission == ToolPermission.READ


def test_attachment_filter_does_not_expose_conversation_import_source():
    for source_type in ("markdown", "image", "pdf"):
        assert ListImportAttachmentsArgs(source_type=source_type).source_type == source_type
    with pytest.raises(ValidationError):
        ListImportAttachmentsArgs(source_type="conversation")

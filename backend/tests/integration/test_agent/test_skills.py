"""Skill 发现、普通工具加载及会话历史测试。"""

import asyncio
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.context import AgentContext
from app.agent.graph import build_graph
from app.agent.skills.manager import SkillManager
from app.agent.skills.registry import SkillsRegistry
from app.exceptions import NotFoundError
from app.tools.executor import ToolExecutor
from app.tools.registry import ToolRegistry
from app.tools.skills.tools import register_skill_tools
from tests.integration.test_agent.agent_fakes import make_llm


def make_skill(tmp_path):
    root = tmp_path / "skills"
    path = root / "learn" / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text("---\nname: learn\ndescription: 学习方法\n---\n版本一正文", encoding="utf-8")
    manager = SkillManager(root, SkillsRegistry.discover(root))
    registry = ToolRegistry()
    register_skill_tools(registry, manager)
    return path, manager, registry


def test_load_skill_is_tool_result_and_survives_across_turns(tmp_path):
    path, manager, registry = make_skill(tmp_path)
    assert registry.names() == ["load_skill"]
    uid, sid = uuid4(), uuid4()
    context = AgentContext(uid, sid, attachment_object_key="附件")
    config = {"configurable": {"thread_id": f"{uid}:{sid}"}}
    saver = InMemorySaver()
    llm = make_llm([
        AIMessage(content="", tool_calls=[{"name": "load_skill", "args": {"name": "learn"}, "id": "1"}]),
        AIMessage(content="完成"),
    ])

    async def run():
        result = await build_graph(llm, registry, checkpointer=saver, skill_manager=manager).ainvoke(
            {"messages": [HumanMessage("学习")], "session_id": str(sid)}, config, context=context,
        )
        tool = next(message for message in result["messages"] if isinstance(message, ToolMessage))
        assert "版本一正文" in tool.content and tool.status == "success"
        assert "learn: 学习方法" in llm.calls[0][0].content
        assert llm.calls[1][0] == llm.calls[0][0]
        assert "版本一正文" not in llm.calls[1][0].content
        assert any(isinstance(message, ToolMessage) and "版本一正文" in message.content for message in llm.calls[1])
        assert "active_skills" not in result and "loaded_skills" not in result
        assert "版本一正文" in str((await saver.aget_tuple(config)).checkpoint)

        path.write_text("---\nname: learn\ndescription: 学习方法\n---\n版本二正文", encoding="utf-8")
        llm2 = make_llm([
            AIMessage(content="", tool_calls=[{"name": "load_skill", "args": {"name": "learn"}, "id": "2"}]),
            AIMessage(content="完成"),
        ])
        result2 = await build_graph(llm2, registry, checkpointer=saver, skill_manager=manager).ainvoke(
            {"messages": [HumanMessage("再次加载")], "session_id": str(sid)}, config, context=context,
        )
        contents = [message.content for message in result2["messages"] if isinstance(message, ToolMessage)]
        assert "版本一正文" in contents[0] and "版本二正文" in contents[1]

    asyncio.run(run())


def test_invalid_and_missing_skill_return_safe_errors(tmp_path):
    path, manager, registry = make_skill(tmp_path)
    executor = ToolExecutor(registry)
    async def run():
        assert not (await executor.execute("load_skill", {"name": "../learn"})).ok
        path.unlink()
        result = await executor.execute("load_skill", {"name": "learn"})
        assert not result.ok and str(path) not in result.error
    asyncio.run(run())
    with pytest.raises(NotFoundError):
        manager.load("../learn")


def test_invalid_encoding_and_oversized_file_are_rejected(tmp_path):
    path, manager, _ = make_skill(tmp_path)
    path.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        manager.load("learn")
    path.write_bytes(b"a" * (1024 * 1024 + 1))
    with pytest.raises(ValueError, match="Skill 文件过大"):
        manager.load("learn")



def test_project_skills_are_discovered_and_loaded():
    from pathlib import Path

    root = Path(__file__).resolve().parents[3] / "skills"
    registry = SkillsRegistry.discover(root)
    assert registry.names() == ["active-recall", "layered-tutoring"]
    manager = SkillManager(root, registry)
    assert "create_practice_questions" in manager.load("active-recall")
    assert "不得声称已保存" in manager.load("active-recall")
    assert "retrieve_knowledge" in manager.load("layered-tutoring")
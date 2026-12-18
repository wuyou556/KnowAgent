"""PostgreSQL Checkpointer 集成测试：独立临时 schema，无真实 LLM 调用。

每条用例创建随机 schema，结束时仅删除该 schema，不修改业务表。
"""

import asyncio
import sys
from contextlib import asynccontextmanager
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from psycopg import AsyncConnection, sql
from psycopg.conninfo import make_conninfo
from pydantic import BaseModel

import app.main as main
import app.bootstrap.agent as agent_bootstrap
from app.agent.checkpointer import open_checkpointer
from app.agent.graph import build_graph
from app.agent.service import compact_agent_context, stream_agent
from app.config.agent import CheckpointSettings, get_checkpoint_settings
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSpec
from tests.integration.test_agent.agent_fakes import make_llm

pytestmark = pytest.mark.postgres


def _run(coro):
    # Windows 的 psycopg 异步连接需要 Selector；不修改整个测试进程的全局策略。
    if sys.platform == "win32":
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            return runner.run(coro)
    return asyncio.run(coro)


@asynccontextmanager
async def _isolated_database():
    settings = get_checkpoint_settings()
    uri = settings.AGENT_CHECKPOINT_DATABASE_URL
    conninfo = make_conninfo(uri, connect_timeout=settings.AGENT_CHECKPOINT_CONNECT_TIMEOUT)
    schema = "checkpoint_test_" + uuid4().hex
    async with await AsyncConnection.connect(conninfo, autocommit=True) as admin:
        await admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            parts = urlsplit(uri)
            query = dict(parse_qsl(parts.query))
            query["options"] = f"-csearch_path={schema}"
            isolated_uri = urlunsplit(parts._replace(query=urlencode(query)))
            yield CheckpointSettings(_env_file=None, AGENT_CHECKPOINT_DATABASE_URL=isolated_uri)
        finally:
            assert schema.startswith("checkpoint_test_") and len(schema) == 48
            await admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def _config(thread):
    return {"configurable": {"thread_id": thread}}


def _input(thread, text):
    return {"session_id": thread, "messages": [HumanMessage(text)]}


def test_reopened_checkpoint_contains_both_summary_and_trimmed_history():
    async def run():
        user_id, session_id = uuid4(), uuid4()
        config = _config(f"{user_id}:{session_id}")
        history = [HumanMessage("需压缩的原问题" * 300), AIMessage("较早回答")]
        recent = [message for number in range(3) for message in (HumanMessage(f"问题{number}"), AIMessage(f"回答{number}"))]
        async with _isolated_database() as settings:
            async with open_checkpointer(settings) as saver:
                graph = build_graph(make_llm([AIMessage("保留下来的历史结论")]), checkpointer=saver)
                await graph.aupdate_state(config, {"session_id": str(session_id), "messages": history + recent}, as_node="post_process")
                await compact_agent_context(graph, user_id, session_id)
            async with open_checkpointer(settings) as saver:
                graph = build_graph(make_llm([]), checkpointer=saver)
                state = (await graph.aget_state(config)).values
                assert state["context_summary"]["text"] == "保留下来的历史结论"
                assert [message.text for message in state["messages"]] == [message.text for message in recent]

    _run(run())


def test_reconnect_and_repeated_setup_preserve_history_and_isolate_threads():
    async def run():
        async with _isolated_database() as settings:
            async with open_checkpointer(settings) as saver:
                await saver.setup()
                first_graph = build_graph(make_llm([AIMessage(content="A1")]), checkpointer=saver)
                await first_graph.ainvoke(_input("a", "Q1"), _config("a"))
                # 同一个 saver 上创建新的 Graph。
                second_graph = build_graph(make_llm([AIMessage(content="A2")]), checkpointer=saver)
                second = await second_graph.ainvoke(_input("a", "Q2"), _config("a"))
                assert [m.text for m in second["messages"]] == ["Q1", "A1", "Q2", "A2"]
                connection = saver.conn
            assert connection.closed

            # 关闭并重建连接和 Graph，模拟应用重启；setup 再次执行。
            async with open_checkpointer(settings) as saver:
                llm = make_llm([AIMessage(content="A3"), AIMessage(content="other answer")])
                graph = build_graph(llm, checkpointer=saver)
                result = await graph.ainvoke(_input("a", "Q3"), _config("a"))
                assert [m.text for m in result["messages"]] == ["Q1", "A1", "Q2", "A2", "Q3", "A3"]
                other = await graph.ainvoke(_input("b", "other question"), _config("b"))
                assert [m.text for m in other["messages"]] == ["other question", "other answer"]
                assert [m.text for m in llm.calls[-1] if isinstance(m, HumanMessage)] == ["other question"]
                connection = saver.conn
            assert connection.closed

    _run(run())


def test_tool_history_and_stream_events_survive_reconnect():
    class Args(BaseModel):
        text: str

    registry = ToolRegistry()
    registry.register(ToolSpec(name="echo", description="echo", args_schema=Args, executor=lambda a: a.text))

    async def run():
        async with _isolated_database() as settings:
            llm = make_llm([
                AIMessage(content="", tool_calls=[{"name": "echo", "args": {"text": "tool result"}, "id": "c1"}]),
                AIMessage(content="answer"),
            ])
            async with open_checkpointer(settings) as saver:
                graph = build_graph(llm, registry, checkpointer=saver)
                events = [e async for e in stream_agent(graph, "a", "question")]
                assert [e["type"] for e in events if e["type"].startswith("tool_")] == ["tool_started", "tool_completed"]
                assert events[-1] == {"type": "agent_completed", "final_response": "answer"}

            async with open_checkpointer(settings) as saver:
                llm = make_llm([AIMessage(content="next answer")])
                graph = build_graph(llm, registry, checkpointer=saver)
                result = await graph.ainvoke(_input("a", "next"), _config("a"))
                assert any(isinstance(m, ToolMessage) and m.tool_call_id == "c1" for m in llm.calls[0])
                assert result["tool_call_count"] == 0
                assert result["pending_tool_calls"] == result["rejected_tool_messages"] == []
                assert result["final_response"] == "next answer"
                assert result["error_info"] == ""

    _run(run())


def test_unavailable_database_fails_startup_clearly():
    async def run():
        settings = CheckpointSettings(_env_file=None,
            AGENT_CHECKPOINT_DATABASE_URL="postgresql://user:private-password@127.0.0.1:1/missing",
            AGENT_CHECKPOINT_CONNECT_TIMEOUT=1,
        )
        with pytest.raises(RuntimeError, match="Checkpointer 初始化失败") as caught:
            async with open_checkpointer(settings):
                pytest.fail("数据库不可用不能启动")
        assert "private-password" not in str(caught.value)

    _run(run())


def test_application_lifespan_reopens_persistent_graph(monkeypatch, agent_run_runtime):
    async def run():
        async with _isolated_database() as settings:
            monkeypatch.setattr(main, "get_checkpoint_settings", lambda: settings)
            models = iter([
                make_llm([AIMessage(content="first answer")]),
                make_llm([AIMessage(content="second answer")]),
            ])
            monkeypatch.setattr(agent_bootstrap, "create_chat_model", lambda: next(models))
            async with main.app.router.lifespan_context(main.app):
                first_graph = main.app.state.agent_graph
                first_connection = main.app.state.agent_checkpointer.conn
                events = [e async for e in stream_agent(first_graph, "persistent", "first question")]
                assert events[-1]["type"] == "agent_completed"
            assert first_connection.closed
            assert not hasattr(main.app.state, "agent_graph")
            async with main.app.router.lifespan_context(main.app):
                graph = main.app.state.agent_graph
                assert graph is not first_graph
                events = [e async for e in stream_agent(graph, "persistent", "second question")]
                assert events[-1] == {"type": "agent_completed", "final_response": "second answer"}
                snapshot = await graph.aget_state(_config("persistent"))
                assert [m.text for m in snapshot.values["messages"]] == [
                    "first question", "first answer", "second question", "second answer",
                ]
                second_connection = main.app.state.agent_checkpointer.conn
            assert second_connection.closed

    _run(run())


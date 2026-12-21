"""Checkpointer 配置、资源生命周期和启动失败测试，不连接外部服务。"""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import ValidationError

import app.agent.checkpointer as module
import app.main as main
import app.bootstrap.agent as agent_bootstrap
from app.config.agent import CheckpointSettings
from tests.integration.test_agent.agent_fakes import make_llm


def _settings(**kwargs):
    return CheckpointSettings(_env_file=None, **kwargs)


def test_checkpoint_config_accepts_postgres_and_rejects_sqlalchemy_uri():
    for scheme in ["postgresql", "postgres"]:
        assert _settings(AGENT_CHECKPOINT_DATABASE_URL=f" {scheme}://localhost/test ").AGENT_CHECKPOINT_DATABASE_URL == f"{scheme}://localhost/test"
    for uri in ["", "sqlite:///test", "postgresql+psycopg://localhost/test"]:
        with pytest.raises(ValidationError, match="postgresql://"):
            _settings(AGENT_CHECKPOINT_DATABASE_URL=uri)
    with pytest.raises(ValidationError):
        _settings(AGENT_CHECKPOINT_CONNECT_TIMEOUT=0)


def _fake_saver(monkeypatch, *, setup_error=None, connect_error=None):
    calls = []
    saver = type("Saver", (), {})()
    saver.setup = AsyncMock(side_effect=setup_error)

    @asynccontextmanager
    async def open_saver(conninfo, *, serde):
        calls.append(("open", conninfo, serde))
        if connect_error:
            raise connect_error
        try:
            yield saver
        finally:
            calls.append(("closed",))

    monkeypatch.setattr(module.AsyncPostgresSaver, "from_conn_string", open_saver)
    return saver, calls


def test_setup_once_and_close_on_normal_exit(monkeypatch):
    saver, calls = _fake_saver(monkeypatch)

    async def run():
        async with module.open_checkpointer(_settings()) as actual:
            assert actual is saver
            saver.setup.assert_awaited_once()
            assert len(calls) == 1
        assert calls[-1] == ("closed",)

    asyncio.run(run())
    assert "connect_timeout=5" in calls[0][1]
    # 安全序列化配置仍能完整恢复工具调用消息。
    serde = calls[0][2]
    assert serde._allowed_msgpack_modules is None
    assert serde.pickle_fallback is False
    messages = [HumanMessage("hi"), AIMessage(content="", tool_calls=[
        {"name": "echo", "id": "c1", "args": {}},
    ]), ToolMessage(content="ok", tool_call_id="c1")]
    assert serde.loads_typed(serde.dumps_typed(messages)) == messages


@pytest.mark.parametrize("phase", ["connect", "setup"])
def test_initialization_failure_is_clear_and_redacts_connection(monkeypatch, phase):
    secret = "postgresql://user:secret-password@bad-host/db"
    error = OSError(secret)
    saver, calls = _fake_saver(monkeypatch, **{f"{phase}_error": error})

    async def run():
        with pytest.raises(RuntimeError, match="Checkpointer 初始化失败") as caught:
            async with module.open_checkpointer(_settings(AGENT_CHECKPOINT_DATABASE_URL=secret)):
                pytest.fail("启动失败后不可进入请求阶段")
        assert "secret-password" not in str(caught.value)
        assert "AGENT_CHECKPOINT_DATABASE_URL" in str(caught.value)
        assert caught.value.__suppress_context__

    asyncio.run(run())
    if phase == "setup":
        assert calls[-1] == ("closed",)
        saver.setup.assert_awaited_once()


def test_runtime_error_is_not_misreported_as_startup_failure(monkeypatch):
    _, calls = _fake_saver(monkeypatch)

    async def run():
        with pytest.raises(ValueError, match="application failed"):
            async with module.open_checkpointer(_settings()):
                raise ValueError("application failed")
        assert calls[-1] == ("closed",)

    asyncio.run(run())


def test_lifespan_shares_graph_and_removes_state_on_shutdown(monkeypatch, agent_run_runtime):
    from langgraph.checkpoint.memory import InMemorySaver

    saver = InMemorySaver()
    lifecycle = []

    @asynccontextmanager
    async def factory(settings):
        lifecycle.append("open")
        try:
            yield saver
        finally:
            lifecycle.append("closed")

    model_factory = lambda: make_llm([AIMessage(content="first"), AIMessage(content="second")])
    monkeypatch.setattr(main, "open_checkpointer", factory)
    monkeypatch.setattr(agent_bootstrap, "create_chat_model", model_factory)

    async def run():
        async with main.app.router.lifespan_context(main.app):
            graph = main.app.state.agent_graph
            assert main.app.state.agent_checkpointer is saver
            config = {"configurable": {"thread_id": "shared"}}
            await graph.ainvoke({"session_id": "shared", "messages": [HumanMessage("one")]}, config)
            result = await graph.ainvoke({"session_id": "shared", "messages": [HumanMessage("two")]}, config)
            assert [m.text for m in result["messages"]] == ["one", "first", "two", "second"]
            assert graph is main.app.state.agent_graph
        assert not hasattr(main.app.state, "agent_graph")
        assert not hasattr(main.app.state, "agent_checkpointer")

    asyncio.run(run())
    assert lifecycle == ["open", "closed"]


def test_graph_initialization_failure_closes_checkpointer(monkeypatch, agent_run_runtime):
    closed = []

    @asynccontextmanager
    async def factory(settings):
        try:
            yield object()
        finally:
            closed.append(True)

    def fail():
        raise ValueError("invalid model config")

    monkeypatch.setattr(main, "open_checkpointer", factory)
    monkeypatch.setattr(agent_bootstrap, "create_chat_model", fail)

    async def run():
        with pytest.raises(ValueError, match="invalid model config"):
            async with main.app.router.lifespan_context(main.app):
                pytest.fail("Graph 未构建成功不能启动")
        assert not hasattr(main.app.state, "agent_graph")
        assert not hasattr(main.app.state, "agent_checkpointer")

    asyncio.run(run())
    assert closed == [True]


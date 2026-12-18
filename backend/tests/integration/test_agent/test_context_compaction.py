"""覆盖手动命令、工具循环内触发、检查点和外置原文的权限边界。"""

from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from app.services.agent_runs import AgentRunManager
from sqlalchemy.orm import sessionmaker
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.agent.context import AgentContext
from app.agent.graph import build_graph
from app.agent.service import compact_agent_context, stream_agent
from app.api.v1.chat import get_conversation_service, router
from app.config.agent import get_agent_settings
from app.config.base import get_storage_settings
from app.crud.agent import create_agent_message
from app.database import Base
from app.exceptions import NotFoundError
from app.models.agent import AgentRun, AgentRunEvent, AgentMessage, AgentSession, ConversationSummaryProposal, DocumentImportTask
from app.models.auth import User
from app.services.context_results import ContextResultStore
from app.services.conversation_service import ConversationService
from app.tools.context_results import ReadContextResultArgs, read_context_result, register_context_tools
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSpec
from tests.integration.test_agent.agent_fakes import make_llm


class EmptyArgs(BaseModel):
    pass


@pytest.fixture
def environment(monkeypatch, tmp_path):
    monkeypatch.setattr(get_storage_settings(), "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(get_agent_settings(), "AGENT_CONTEXT_OFFLOAD_THRESHOLD_CHARS", 800)
    return AgentContext(user_id=uuid4(), session_id=uuid4())


def _turn(number, result, *, question=None):
    call_id = f"调用-{number}"
    return [
        HumanMessage(question or f"第{number}轮问题", id=f"用户-{number}"),
        AIMessage("", id=f"调用消息-{number}", tool_calls=[{"name": "lookup", "args": {}, "id": call_id}]),
        ToolMessage(result, id=f"结果-{number}", tool_call_id=call_id, name="lookup"),
        AIMessage(f"第{number}轮回答", id=f"回答-{number}"),
    ]


def _config(context):
    return {"configurable": {"thread_id": f"{context.user_id}:{context.session_id}"}}


def _graph(model, *, lookup_result="结果"):
    registry = ToolRegistry()
    register_context_tools(registry)
    registry.register(ToolSpec(name="lookup", description="查找", args_schema=EmptyArgs, executor=lambda args: lookup_result))
    return build_graph(model, registry, checkpointer=InMemorySaver())


async def _seed(graph, context, messages):
    await graph.aupdate_state(_config(context), {
        "session_id": str(context.session_id), "messages": messages,
    }, as_node="post_process")


@pytest.mark.asyncio
async def test_manual_command_keeps_three_turns_and_visible_history(environment, tmp_path):
    context = environment
    original = "原文\r\n甲乙📘" * 700
    history = _turn(1, original) + _turn(2, "等" * 800) + _turn(3, original) + _turn(4, "短结果") + _turn(5, "短结果")
    model = make_llm([AIMessage("前两轮已确认目标"), AIMessage("接续回答")])
    graph = _graph(model)
    await _seed(graph, context, history)

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[
        User.__table__, AgentSession.__table__, AgentMessage.__table__, AgentRun.__table__, AgentRunEvent.__table__,
        ConversationSummaryProposal.__table__, DocumentImportTask.__table__,
    ])
    try:
        with Session(engine) as db:
            db.add(User(id=context.user_id, username="owner", password_hash="hash"))
            db.add(AgentSession(id=context.session_id, user_id=context.user_id))
            db.flush()
            for index in range(0, len(history), 4):
                turn_id = uuid4()
                create_agent_message(db, session_id=context.session_id, turn_id=turn_id, role="user", content=history[index].text)
                create_agent_message(db, session_id=context.session_id, turn_id=turn_id, role="assistant", content=history[index + 3].text)
            db.commit()
            service = ConversationService(db, context.user_id)
            app = FastAPI()
            app.include_router(router)
            app.state.agent_runs = AgentRunManager(graph, sessionmaker(bind=engine))
            app.dependency_overrides[get_conversation_service] = lambda: service
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post("/agent/chat", json={
                    "session_id": str(context.session_id), "turn_id": str(uuid4()), "message": " /compact  ",
                })
                assert response.status_code == 202, response.text
                stream = await client.get(f"/agent/runs/{response.json()['run_id']}/events")
                assert "上下文已压缩" in stream.text
                visible = await client.get(f"/agent/sessions/{context.session_id}/messages")
                assert [m["content"] for m in visible.json()["messages"]] == [
                    message.text for message in history if isinstance(message, HumanMessage) or (
                        isinstance(message, AIMessage) and not message.tool_calls
                    )
                ]
            assert db.scalar(select(func.count()).select_from(ConversationSummaryProposal)) == 0
            assert db.get(AgentSession, context.session_id).summary_cursor_id is None
    finally:
        engine.dispose()

    state = (await graph.aget_state(_config(context))).values
    assert state["messages"] == history[8:]
    assert state["context_summary"]["through_message_id"] == "回答-2"
    assert state["context_summary"]["version"] == 1
    reference, = state["context_summary"]["references"]
    assert len(list(tmp_path.rglob("context-*.txt"))) == 1
    assert len(model.calls) == 1 and "/compact" not in model.calls[0][-1].text
    assert original not in model.calls[0][-1].text
    assert "等" * 800 in model.calls[0][-1].text

    first = await read_context_result(ReadContextResultArgs(reference_id=reference), context)
    second = await read_context_result(ReadContextResultArgs(reference_id=reference, offset=first["下一位置"]), context)
    assert first["正文"] + second["正文"] == original
    assert second["下一位置"] is None
    for other in (AgentContext(uuid4(), context.session_id), AgentContext(context.user_id, uuid4())):
        with pytest.raises(NotFoundError):
            await ContextResultStore(other).read(UUID(reference), 0, 1)

    events = [event async for event in stream_agent(graph, str(context.session_id), "继续", context.user_id)]
    assert events[-1]["final_response"] == "接续回答"
    assert "前两轮已确认目标" in model.calls[-1][1].text and reference in model.calls[-1][1].text
    assert [m.id for m in model.calls[-1] if isinstance(m, ToolMessage)] == ["结果-3", "结果-4", "结果-5"]


@pytest.mark.asyncio
async def test_tool_results_can_trigger_automatic_compaction_without_affecting_current_turn(environment, monkeypatch):
    context = environment
    monkeypatch.setattr(get_agent_settings(), "AGENT_CONTEXT_INPUT_BUDGET_TOKENS", 12_000)
    active_result = "现" * 14_000
    recent_result = "近" * 900
    model = make_llm([
        AIMessage("", tool_calls=[{"name": "lookup", "args": {}, "id": "本轮调用"}]),
        AIMessage("从较早轮次得到的结论"),
        AIMessage("本轮回答"),
    ])
    graph = _graph(model, lookup_result=active_result)
    await _seed(graph, context, _turn(1, "旧" * 5_000, question="原始问题" * 500) + _turn(2, recent_result) + _turn(3, "短") + _turn(4, "短"))

    events = [event async for event in stream_agent(graph, str(context.session_id), "本轮问题", context.user_id)]

    assert events[-1] == {"type": "agent_completed", "final_response": "本轮回答"}
    assert all("从较早轮次得到的结论" not in event.get("content", "") for event in events)
    assert len(model.calls) == 3
    assert any(isinstance(m, ToolMessage) and m.id == "结果-1" for m in model.calls[0])
    assert "可回读" in model.calls[2][1].text
    assert [m.content for m in model.calls[2] if isinstance(m, ToolMessage)] == [recent_result, "短", "短", active_result]
    assert (await graph.aget_state(_config(context))).values["context_summary"]["through_message_id"] == "回答-1"


@pytest.mark.asyncio
async def test_incremental_summary_only_receives_new_complete_turns(environment):
    context = environment
    model = make_llm([AIMessage("第一版摘要"), AIMessage("第二版摘要")])
    graph = _graph(model)
    incomplete = HumanMessage("中断的轮次", id="中断")
    history = _turn(1, "首个原文" * 100) + [incomplete] + _turn(2, "第二轮原文" * 100) + _turn(3, "短") + _turn(4, "短")
    await _seed(graph, context, history)

    await compact_agent_context(graph, context.user_id, context.session_id)
    await _seed(graph, context, _turn(5, "短"))
    await compact_agent_context(graph, context.user_id, context.session_id)
    state = (await graph.aget_state(_config(context))).values

    assert state["messages"][0] == incomplete
    assert state["context_summary"]["first_message_id"] == "用户-1"
    assert state["context_summary"]["through_message_id"] == "回答-2"
    assert state["context_summary"]["version"] == 2
    assert "第一版摘要" in model.calls[1][-1].text and "第二轮原文" in model.calls[1][-1].text
    assert "首个原文" not in model.calls[1][-1].text and "中断的轮次" not in model.calls[1][-1].text


@pytest.mark.asyncio
async def test_failed_offload_keeps_original_and_prevents_trimming(environment, monkeypatch):
    context = environment
    model = make_llm([])
    graph = _graph(model)
    history = _turn(1, "长" * 2_000) + _turn(2, "短") + _turn(3, "短") + _turn(4, "短")
    await _seed(graph, context, history)
    monkeypatch.setattr(ContextResultStore, "save", AsyncMock(side_effect=OSError("写入失败")))

    event = await compact_agent_context(graph, context.user_id, context.session_id)

    assert event == {"type": "agent_error", "code": "AGENT_CONTEXT_COMPACTION_FAILED"}
    state = (await graph.aget_state(_config(context))).values
    assert state["messages"] == history and "context_summary" not in state
    assert not model.calls


@pytest.mark.asyncio
async def test_empty_summary_preserves_turn_and_reuses_offloaded_reference_on_retry(environment, tmp_path):
    context = environment
    model = make_llm([AIMessage(""), AIMessage("整理后的有效摘要")])
    graph = _graph(model)
    history = _turn(1, "长" * 2_000) + _turn(2, "短") + _turn(3, "短") + _turn(4, "短")
    await _seed(graph, context, history)

    result = await compact_agent_context(graph, context.user_id, context.session_id)
    assert "部分" in result["final_response"]
    state = (await graph.aget_state(_config(context))).values
    assert "context_summary" not in state
    assert [message.id for message in state["messages"]] == [message.id for message in history]
    archived = state["messages"][2]
    assert archived.tool_call_id == history[2].tool_call_id
    original_file, = tmp_path.rglob("context-*.txt")

    await compact_agent_context(graph, context.user_id, context.session_id)
    compacted = (await graph.aget_state(_config(context))).values
    assert compacted["messages"] == history[4:]
    assert compacted["context_summary"]["version"] == 1
    assert list(tmp_path.rglob("context-*.txt")) == [original_file]


@pytest.mark.asyncio
async def test_hard_budget_preserves_current_turn_and_returns_readable_failure(environment, monkeypatch):
    context = environment
    monkeypatch.setattr(get_agent_settings(), "AGENT_CONTEXT_INPUT_BUDGET_TOKENS", 2_500)
    model = make_llm([AIMessage("短消息可以继续")])
    graph = _graph(model)
    message = "本轮输入" * 1_500
    events = [event async for event in stream_agent(graph, str(context.session_id), message, context.user_id)]
    assert events[-1]["code"] == "AGENT_CONTEXT_LIMIT"
    assert "超出输入上限" in events[-1]["message"]
    state = (await graph.aget_state(_config(context))).values
    assert [m.text for m in state["messages"]] == [message]
    assert not model.calls

    follow_up = [event async for event in stream_agent(graph, str(context.session_id), "短消息", context.user_id)]
    assert follow_up[-1]["final_response"] == "短消息可以继续"
    assert [m.text for m in model.calls[-1] if isinstance(m, HumanMessage)] == ["短消息"]

"""第 6 课验收：LangGraph Checkpointer 会话上下文与每轮状态边界。"""

from uuid import UUID
import asyncio

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from app.agent.graph import build_graph
from app.agent.service import stream_agent
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSpec
from tests.integration.test_agent.agent_fakes import FailingFakeChatModel, make_llm


class EmptyArgs(BaseModel):
    pass


def _run(graph, session_id, text):
    return asyncio.run(graph.ainvoke({
        "session_id": session_id,
        "messages": [HumanMessage(text)],
    }, config={"configurable": {"thread_id": session_id}}))


def _registry(calls=None):
    registry = ToolRegistry()

    def execute(args):
        if calls is not None:
            calls.append("called")
        return "tool result"

    registry.register(ToolSpec(
        name="echo", description="回显", args_schema=EmptyArgs, executor=execute,
    ))
    return registry


def test_same_thread_restores_messages_without_duplicate_history():
    llm = make_llm([
        AIMessage(content="第一轮回答"),
        AIMessage(content="第二轮回答"),
    ])
    graph = build_graph(llm, checkpointer=InMemorySaver())

    first = _run(graph, "session-a", "第一轮问题")
    second = _run(graph, "session-a", "第二轮问题")

    assert [m.text for m in second["messages"]] == [
        "第一轮问题", "第一轮回答", "第二轮问题", "第二轮回答",
    ]
    assert len(llm.calls) == 2
    assert [m.text for m in llm.calls[1] if isinstance(m, (HumanMessage, AIMessage))] == [
        "第一轮问题", "第一轮回答", "第二轮问题",
    ]
    assert len(first["messages"]) == 2


def test_different_threads_are_isolated():
    llm = make_llm([
        AIMessage(content="A 的回答"),
        AIMessage(content="B 的回答"),
    ])
    graph = build_graph(llm, checkpointer=InMemorySaver())

    _run(graph, "session-a", "A 的问题")
    _run(graph, "session-b", "B 的问题")

    assert [m.text for m in llm.calls[0] if isinstance(m, HumanMessage)] == ["A 的问题"]
    assert [m.text for m in llm.calls[1] if isinstance(m, HumanMessage)] == ["B 的问题"]


def test_tool_messages_remain_in_checkpoint_context():
    llm = make_llm([
        AIMessage(content="", tool_calls=[{"name": "echo", "args": {}, "id": "call-1"}]),
        AIMessage(content="工具回答"),
        AIMessage(content="继续回答"),
    ])
    graph = build_graph(llm, _registry(), checkpointer=InMemorySaver())

    _run(graph, "session-a", "调用工具")
    _run(graph, "session-a", "继续")

    second_call = llm.calls[2]
    assert any(isinstance(message, AIMessage) and message.tool_calls for message in second_call)
    assert any(isinstance(message, ToolMessage) and message.tool_call_id == "call-1" for message in second_call)


def test_tool_budget_resets_on_each_checkpointed_turn():
    calls = []
    llm = make_llm([
        AIMessage(content="", tool_calls=[{"name": "echo", "args": {}, "id": "call-1"}]),
        AIMessage(content="第一轮回答"),
        AIMessage(content="", tool_calls=[{"name": "echo", "args": {}, "id": "call-2"}]),
        AIMessage(content="第二轮回答"),
    ])
    graph = build_graph(llm, _registry(calls), checkpointer=InMemorySaver())

    first = _run(graph, "session-a", "第一轮")
    second = _run(graph, "session-a", "第二轮")

    assert calls == ["called", "called"]
    assert first["tool_call_count"] == 1
    assert second["tool_call_count"] == 1


def test_stream_agent_uses_thread_checkpoint_and_keeps_event_contract():
    llm = make_llm([
        AIMessage(content="第一轮回答"),
        AIMessage(content="第二轮回答"),
    ])
    graph = build_graph(llm, checkpointer=InMemorySaver())

    async def collect():
        first = [event async for event in stream_agent(graph, "00000000-0000-0000-0000-000000000002", "第一轮", UUID("00000000-0000-0000-0000-000000000001"))]
        second = [event async for event in stream_agent(graph, "00000000-0000-0000-0000-000000000002", "第二轮", UUID("00000000-0000-0000-0000-000000000001"))]
        return first, second

    first, second = asyncio.run(collect())
    assert first[-1] == {"type": "agent_completed", "final_response": "第一轮回答"}
    assert second[-1] == {"type": "agent_completed", "final_response": "第二轮回答"}
    assert [m.text for m in llm.calls[1] if isinstance(m, HumanMessage)] == ["第一轮", "第二轮"]


def test_llm_failure_emits_error_without_completion():
    llm = FailingFakeChatModel(messages=iter([]), calls=[], bound_tools=[])
    graph = build_graph(llm, checkpointer=InMemorySaver())

    async def collect():
        return [event async for event in stream_agent(graph, "00000000-0000-0000-0000-000000000002", "失败请求", UUID("00000000-0000-0000-0000-000000000001"))]

    events = asyncio.run(collect())
    assert events[0] == {"type": "agent_started"}
    assert events[-1]["type"] == "agent_error"
    assert not any(event["type"] == "agent_completed" for event in events)


"""第 4 课验收：执行前拒绝、调用预算、消息协议和工具事件。"""

from uuid import UUID
import asyncio

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import BaseModel

from app.agent.graph import build_graph
from app.agent.service import stream_agent
from app.config.agent import get_agent_settings
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec
from tests.integration.test_agent.agent_fakes import make_llm


class EchoArgs(BaseModel):
    text: str


@pytest.fixture
def registry_and_calls():
    calls = []
    registry = ToolRegistry()

    for name, permission in [
        ("echo", ToolPermission.READ),
        ("write", ToolPermission.WRITE),
        ("delete", ToolPermission.DELETE),
    ]:
        async def execute(args, name=name):
            calls.append((name, args.text))
            return args.text

        registry.register(ToolSpec(
            name=name, description=name, args_schema=EchoArgs,
            executor=execute, permission=permission,
        ))
    return registry, calls


def _call(call_id, name="echo", args=None):
    return {"name": name, "args": {"text": call_id} if args is None else args, "id": call_id}


def _graph(monkeypatch, registry, limit, batches):
    monkeypatch.setattr(get_agent_settings(), "AGENT_MAX_TOOL_CALLS", limit)
    llm = make_llm([
        *[AIMessage(content="", tool_calls=batch) for batch in batches],
        AIMessage(content="根据已有信息作答"),
    ])
    return build_graph(llm, registry), llm


def _run(graph):
    async def collect():
        state = None
        events, validations = [], []
        async for part in graph.astream(
            {"messages": [HumanMessage("hi")], "session_id": "s1"},
            stream_mode=["values", "custom", "updates"], version="v2",
        ):
            if part["type"] == "values":
                state = part["data"]
            elif part["type"] == "custom":
                events.append(part["data"])
            elif "validate_tool_calls" in part["data"]:
                validations.append(part["data"]["validate_tool_calls"])
        return state, events, validations

    return asyncio.run(collect())


def _messages(state):
    return [m for m in state["messages"] if isinstance(m, ToolMessage)]


def _assert_events(events, call_ids):
    for event_type in ["tool_started", "tool_completed"]:
        assert [e["call_id"] for e in events if e["type"] == event_type] == call_ids
    assert len(events) == 2 * len(call_ids)
    for call_id in call_ids:
        pair = [e["type"] for e in events if e["call_id"] == call_id]
        assert pair == ["tool_started", "tool_completed"]


def test_batch_limit_and_validation_message_order(monkeypatch, registry_and_calls):
    registry, calls = registry_and_calls
    graph, llm = _graph(monkeypatch, registry, 2, [[_call("a"), _call("b"), _call("c")]])
    state, events, validations = _run(graph)

    assert calls == [("echo", "a"), ("echo", "b")]
    assert state["tool_call_count"] == 2
    messages = _messages(state)
    assert [m.tool_call_id for m in messages] == ["a", "b", "c"]
    assert [m.status for m in messages] == ["success", "success", "error"]
    assert "2 次" in messages[-1].content
    assert "根据已有信息" in messages[-1].content
    assert messages[-1] in llm.calls[-1]
    assert "messages" not in validations[0]
    assert [tc["id"] for tc in validations[0]["pending_tool_calls"]] == ["a", "b"]
    assert validations[0]["rejected_tool_messages"] == [messages[-1]]
    assert state["pending_tool_calls"] == state["rejected_tool_messages"] == []
    _assert_events(events, ["a", "b"])


def test_budget_accumulates_across_agent_iterations(monkeypatch, registry_and_calls):
    registry, calls = registry_and_calls
    graph, _ = _graph(monkeypatch, registry, 3, [
        [_call("a"), _call("b")], [_call("c"), _call("d")],
    ])
    state, events, _ = _run(graph)

    assert calls == [("echo", "a"), ("echo", "b"), ("echo", "c")]
    assert state["tool_call_count"] == 3
    assert [m.status for m in _messages(state)] == ["success"] * 3 + ["error"]
    _assert_events(events, ["a", "b", "c"])


@pytest.mark.parametrize("denied_name, reason", [
    ("missing", "不存在"), ("write", "需要用户确认"), ("delete", "需要用户确认"),
])
def test_rejection_does_not_spend_budget(monkeypatch, registry_and_calls, denied_name, reason):
    registry, calls = registry_and_calls
    graph, llm = _graph(monkeypatch, registry, 1, [[_call("denied", denied_name), _call("ok")]])
    state, events, _ = _run(graph)

    assert calls == [("echo", "ok")]
    assert state["tool_call_count"] == 1
    messages = _messages(state)
    # 统一由 tools 节点先追加执行结果，再追加拒绝结果。
    assert [m.tool_call_id for m in messages] == ["ok", "denied"]
    assert messages[-1].status == "error"
    assert reason in messages[-1].content
    if denied_name == "missing":
        assert all(name in messages[-1].content for name in registry.names())
    else:
        assert "当前阶段不支持" in messages[-1].content
        assert denied_name in messages[-1].content
    assert messages[-1] in llm.calls[-1]
    _assert_events(events, ["ok"])


@pytest.mark.parametrize("limit, batch", [
    (0, [_call("capped")]),
    (1, [_call("unknown", "missing"), _call("write", "write"), _call("delete", "delete")]),
])
def test_all_rejected_still_returns_to_agent(monkeypatch, registry_and_calls, limit, batch):
    registry, calls = registry_and_calls
    graph, llm = _graph(monkeypatch, registry, limit, [batch])
    state, events, _ = _run(graph)

    assert not calls
    assert state["tool_call_count"] == 0
    messages = _messages(state)
    assert [m.tool_call_id for m in messages] == [tc["id"] for tc in batch]
    assert all(m.status == "error" and m.content for m in messages)
    assert len(llm.calls) == 2
    assert state["final_response"] == "根据已有信息作答"
    _assert_events(events, [])


def test_empty_registry_reports_no_available_tools(monkeypatch):
    graph, _ = _graph(monkeypatch, ToolRegistry(), 1, [[_call("unknown", "missing")]])
    state, events, _ = _run(graph)

    assert "可用工具：(无)" in _messages(state)[0].content
    assert state["tool_call_count"] == 0
    _assert_events(events, [])


def test_invalid_arguments_spend_budget_and_allow_correction(monkeypatch, registry_and_calls):
    registry, calls = registry_and_calls
    graph, llm = _graph(monkeypatch, registry, 2, [
        [_call("invalid", args={})], [_call("corrected"), _call("over_limit")],
    ])
    state, events, _ = _run(graph)

    messages = _messages(state)
    assert [m.tool_call_id for m in messages] == ["invalid", "corrected", "over_limit"]
    assert [m.status for m in messages] == ["error", "success", "error"]
    assert "参数校验失败" in messages[0].content
    assert messages[0] in llm.calls[1]
    assert "上限" in messages[-1].content
    assert calls == [("echo", "corrected")]
    assert state["tool_call_count"] == 2
    _assert_events(events, ["invalid", "corrected"])
    assert [e["ok"] for e in events if e["type"] == "tool_completed"] == [False, True]


def test_rejections_do_not_leak_into_next_iteration(monkeypatch, registry_and_calls):
    registry, calls = registry_and_calls
    graph, _ = _graph(monkeypatch, registry, 2, [
        [_call("unknown", "missing"), _call("a")], [_call("b")],
    ])
    state, events, _ = _run(graph)

    assert [m.tool_call_id for m in _messages(state)] == ["a", "unknown", "b"]
    assert calls == [("echo", "a"), ("echo", "b")]
    assert state["tool_call_count"] == 2
    assert state["pending_tool_calls"] == state["rejected_tool_messages"] == []
    _assert_events(events, ["a", "b"])


def test_budget_resets_for_next_user_turn(monkeypatch, registry_and_calls):
    registry, calls = registry_and_calls
    monkeypatch.setattr(get_agent_settings(), "AGENT_MAX_TOOL_CALLS", 1)
    llm = make_llm([
        AIMessage(content="", tool_calls=[_call("a")]), AIMessage(content="第一轮"),
        AIMessage(content="", tool_calls=[_call("b")]), AIMessage(content="第二轮"),
    ])
    graph = build_graph(llm, registry)
    first, _, _ = _run(graph)
    second = asyncio.run(graph.ainvoke({
        **first, "messages": [*first["messages"], HumanMessage("继续")],
    }))

    assert calls == [("echo", "a"), ("echo", "b")]
    assert first["tool_call_count"] == second["tool_call_count"] == 1
    assert second["final_response"] == "第二轮"


def test_service_forwards_only_allowed_tool_events(monkeypatch, registry_and_calls):
    registry, calls = registry_and_calls
    graph, _ = _graph(monkeypatch, registry, 2, [[_call("a"), _call("b"), _call("c")]])

    async def collect():
        return [event async for event in stream_agent(graph, "00000000-0000-0000-0000-000000000002", "hi", UUID("00000000-0000-0000-0000-000000000001"))]

    events = asyncio.run(collect())
    _assert_events([e for e in events if e["type"].startswith("tool_")], ["a", "b"])
    assert calls == [("echo", "a"), ("echo", "b")]
    assert events[-1] == {"type": "agent_completed", "final_response": "根据已有信息作答"}
    assert not any(e["type"] == "agent_error" for e in events)


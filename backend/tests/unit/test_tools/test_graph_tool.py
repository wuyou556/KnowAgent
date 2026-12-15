"""Graph Tool 验收：使用真实编译子图，不请求外部服务。"""

from uuid import UUID
import asyncio
import json
from typing import NotRequired, TypedDict

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from app.agent.graph import build_graph
from app.agent.service import stream_agent
from app.config.agent import get_agent_settings
from app.tools.executor import ToolExecutor
from app.tools.graph_tool import make_graph_tool
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission
from tests.integration.test_agent.agent_fakes import make_llm


class TopicArgs(BaseModel):
    topic: str


class DemoState(TypedDict):
    topic: str
    normalized_topic: NotRequired[str]
    summary: NotRequired[str]


def _demo_graph(trace, finish=None):
    def normalize(state):
        trace.append(("normalize", dict(state)))
        return {"normalized_topic": state["topic"].strip().upper()}

    async def summarize(state):
        trace.append(("summarize", dict(state)))
        if finish is not None:
            return await finish(state)
        return {"summary": f"Summary: {state['normalized_topic']}"}

    builder = StateGraph(DemoState)
    builder.add_node("normalize", normalize)
    builder.add_node("summarize", summarize)
    builder.add_edge(START, "normalize")
    builder.add_edge("normalize", "summarize")
    builder.add_edge("summarize", END)
    return builder.compile()


def _spec(trace, **overrides):
    return make_graph_tool(**{
        "name": "summarize_topic", "description": "生成主题摘要",
        "args_schema": TopicArgs, "graph": _demo_graph(trace),
        "input_mapper": lambda args: {"topic": args.topic},
        "output_mapper": lambda state: state["summary"],
        "display_name": "整理主题", **overrides,
    })


def _registry(spec):
    registry = ToolRegistry()
    registry.register(spec)
    return registry


def _call(call_id="g1", args=None):
    return {"name": "summarize_topic", "args": {"topic": " python "} if args is None else args, "id": call_id}


def _main(spec, tool_calls=None):
    llm = make_llm([
        AIMessage(content="", tool_calls=tool_calls if tool_calls is not None else [_call()]),
        AIMessage(content="最终回答"),
    ])
    return build_graph(llm, _registry(spec)), llm


def _run(graph):
    async def collect():
        result, events = None, []
        async for part in graph.astream(
            {"session_id": "private-session", "messages": [HumanMessage("private history")]},
            stream_mode=["values", "custom"], version="v2",
        ):
            if part["type"] == "values":
                result = part["data"]
            else:
                events.append(part["data"])
        return result, events
    return asyncio.run(collect())


def _tool_messages(result):
    return [m for m in result["messages"] if isinstance(m, ToolMessage)]


def _assert_pair(events, call_id="g1", ok=True):
    assert events == [
        {"type": "tool_started", "tool": "整理主题", "call_id": call_id},
        {"type": "tool_completed", "tool": "整理主题", "call_id": call_id, "ok": ok},
    ]


def test_registration_metadata_and_schema():
    spec = _spec([], timeout=1.25, permission=ToolPermission.DELETE)
    registry = _registry(spec)
    tool = registry.to_openai_tools()[0]
    assert registry.get(spec.name) is spec
    assert tool == {"type": "function", "function": {
        "name": "summarize_topic", "description": "生成主题摘要",
        "parameters": TopicArgs.model_json_schema(),
    }}
    assert spec.display_name == "整理主题"
    assert spec.permission == ToolPermission.DELETE
    assert spec.timeout == 1.25
    assert spec.retryable is False


def test_nodes_run_in_order_with_isolated_state_and_mapped_result():
    trace, mapped_args = [], []

    def input_mapper(args):
        mapped_args.append(args)
        return {"topic": args.topic}

    graph, llm = _main(_spec(trace, input_mapper=input_mapper))
    result, events = _run(graph)
    assert isinstance(mapped_args[0], TopicArgs)
    assert trace == [
        ("normalize", {"topic": " python "}),
        ("summarize", {"topic": " python ", "normalized_topic": "PYTHON"}),
    ]
    messages = _tool_messages(result)
    assert len(messages) == 1
    assert messages[0].content == "Summary: PYTHON"
    assert messages[0].name == "summarize_topic"
    assert messages[0].tool_call_id == "g1"
    assert messages[0].status == "success"
    assert messages[0] in llm.calls[-1]
    assert result["tool_call_count"] == 1
    assert result["final_response"] == "最终回答"
    assert "topic" not in result and "summary" not in result
    _assert_pair(events)


def test_invalid_args_skip_mapping_and_graph_but_spend_budget(monkeypatch):
    trace = []

    def forbidden_mapper(args):
        pytest.fail("参数校验失败时不应调用输入映射")

    monkeypatch.setattr(get_agent_settings(), "AGENT_MAX_TOOL_CALLS", 1)
    graph, llm = _main(_spec(trace, input_mapper=forbidden_mapper), [_call(args={}), _call("g2")])
    result, events = _run(graph)
    assert trace == []
    messages = _tool_messages(result)
    assert [m.status for m in messages] == ["error", "error"]
    assert "参数校验失败" in messages[0].content
    assert "topic" in messages[0].content
    assert "上限" in messages[1].content
    assert result["tool_call_count"] == 1
    assert all(m in llm.calls[-1] for m in messages)
    assert result["final_response"] == "最终回答"
    _assert_pair(events, ok=False)


@pytest.mark.parametrize("failure_site", ["input", "node", "output"])
def test_errors_flow_through_executor_without_retry(failure_site):
    trace, failures = [], []

    def fail(value):
        failures.append(failure_site)
        raise RuntimeError(f"{failure_site} failed")

    async def finish(state):
        return fail(state)

    overrides = {}
    if failure_site == "input":
        overrides["input_mapper"] = fail
    elif failure_site == "node":
        overrides["graph"] = _demo_graph(trace, finish)
    else:
        overrides["output_mapper"] = fail
    graph, llm = _main(_spec(trace, **overrides))
    result, events = _run(graph)
    message = _tool_messages(result)[0]
    assert message.status == "error"
    assert "工具暂时不可用" in message.content
    assert f"{failure_site} failed" not in message.content
    assert failures == [failure_site]
    assert len(trace) == (0 if failure_site == "input" else 2)
    assert message in llm.calls[-1]
    assert result["tool_call_count"] == 1
    assert result["final_response"] == "最终回答"
    _assert_pair(events, ok=False)


def test_timeout_cancels_subgraph_and_returns_error_without_retry():
    trace, lifecycle = [], []

    async def finish(state):
        lifecycle.append("started")
        try:
            await asyncio.Event().wait()
        finally:
            lifecycle.append("cancelled")

    graph, llm = _main(_spec(trace, graph=_demo_graph(trace, finish), timeout=0.1))
    result, events = _run(graph)
    message = _tool_messages(result)[0]
    assert lifecycle == ["started", "cancelled"]
    assert len(trace) == 2
    assert message.status == "error" and "执行超时" in message.content
    assert message in llm.calls[-1]
    assert result["final_response"] == "最终回答"
    assert result["tool_call_count"] == 1
    _assert_pair(events, ok=False)


@pytest.mark.parametrize("permission, limit, reason", [
    (ToolPermission.READ, 0, "上限"),
    (ToolPermission.WRITE, 1, "需要用户确认"),
    (ToolPermission.DELETE, 1, "需要用户确认"),
])
def test_rejection_skips_subgraph_and_events(monkeypatch, permission, limit, reason):
    trace = []
    monkeypatch.setattr(get_agent_settings(), "AGENT_MAX_TOOL_CALLS", limit)
    graph, _ = _main(_spec(trace, permission=permission))
    result, events = _run(graph)
    assert trace == events == []
    assert result["tool_call_count"] == 0
    message = _tool_messages(result)[0]
    assert message.status == "error" and reason in message.content
    assert result["final_response"] == "最终回答"


@pytest.mark.parametrize("structured", [False, True])
def test_parallel_calls_keep_their_own_state_and_result(structured):
    trace = []
    mapper = (lambda state: {"summary": state["summary"]}) if structured else (lambda state: state["summary"])
    graph, _ = _main(_spec(trace, output_mapper=mapper), [
        _call("g1", {"topic": "alpha"}), _call("g2", {"topic": "beta"}),
    ])
    result, events = _run(graph)
    messages = _tool_messages(result)
    contents = [json.loads(m.content)["summary"] if structured else m.content for m in messages]
    assert contents == ["Summary: ALPHA", "Summary: BETA"]
    assert [m.tool_call_id for m in messages] == ["g1", "g2"]
    assert result["tool_call_count"] == 2
    assert len(events) == 4
    for call_id in ["g1", "g2"]:
        _assert_pair([e for e in events if e["call_id"] == call_id], call_id)


def test_pydantic_output_uses_existing_executor_serialization():
    class Summary(BaseModel):
        text: str

    spec = _spec([], output_mapper=lambda state: Summary(text=state["summary"]))
    result = asyncio.run(ToolExecutor(_registry(spec)).execute(spec.name, {"topic": "python"}))
    assert result.ok
    assert json.loads(result.content) == {"text": "Summary: PYTHON"}


def test_service_filters_child_llm_tokens_and_only_emits_outer_tool_pair():
    trace = []
    child_llm = make_llm([AIMessage(content="private child tokens")])

    async def finish(state):
        response = await child_llm.ainvoke([HumanMessage(state["normalized_topic"])])
        return {"summary": response.text}

    graph, main_llm = _main(_spec(trace, graph=_demo_graph(trace, finish)))

    async def collect():
        return [event async for event in stream_agent(graph, "00000000-0000-0000-0000-000000000002", "hi", UUID("00000000-0000-0000-0000-000000000001"))]

    events = asyncio.run(collect())
    assert len(child_llm.calls) == 1
    assert any(isinstance(m, ToolMessage) and m.content == "private child tokens" for m in main_llm.calls[-1])
    assert "".join(e["content"] for e in events if e["type"] == "message_delta") == "最终回答"
    _assert_pair([e for e in events if e["type"].startswith("tool_")])
    assert events[-1] == {"type": "agent_completed", "final_response": "最终回答"}


def test_defaults_preserve_safe_execution_policy():
    spec = make_graph_tool(
        name="demo", description="demo", args_schema=TopicArgs, graph=_demo_graph([]),
        input_mapper=lambda args: {"topic": args.topic},
        output_mapper=lambda state: state["summary"],
    )
    assert spec.permission == ToolPermission.READ
    assert spec.display_name == "demo"
    assert spec.timeout == 30.0
    assert spec.retryable is False


@pytest.mark.parametrize("error", [TimeoutError("temporary timeout"), RuntimeError("temporary upstream failure")])
def test_retryable_child_errors_do_not_restart_whole_graph(error):
    trace, attempts = [], []

    async def finish(state):
        attempts.append(state["topic"])
        raise error

    spec = _spec(trace, graph=_demo_graph(trace, finish))
    executor = ToolExecutor(_registry(spec), max_retries=2, backoff_base=0)
    result = asyncio.run(executor.execute(spec.name, {"topic": "python"}))
    assert not result.ok
    assert attempts == ["python"]
    assert [name for name, _ in trace] == ["normalize", "summarize"]


def test_caller_cancellation_propagates_to_child_graph():
    async def run():
        started = asyncio.Event()
        cancelled = []

        async def finish(state):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)

        spec = _spec([], graph=_demo_graph([], finish))
        task = asyncio.create_task(ToolExecutor(_registry(spec)).execute(spec.name, {"topic": "python"}))
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert cancelled == [True]
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())


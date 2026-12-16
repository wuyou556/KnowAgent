"""Tool Registry / Executor 测试：校验、超时、重试、并发，不调真实 API。"""

from uuid import UUID
import asyncio
import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import BaseModel

from app.agent.graph import build_graph
from app.agent.service import stream_agent
from app.exceptions import ConflictError
from app.tools.executor import ToolExecutor
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec
from tests.integration.test_agent.agent_fakes import make_llm


class EchoArgs(BaseModel):
    text: str


def _spec(name="echo", executor=None, **extra) -> ToolSpec:
    return ToolSpec(
        name=name,
        description=f"{name} 工具",
        args_schema=EchoArgs,
        executor=executor or (lambda args: args.text),
        display_name=extra.pop("display_name", "回显"),
        **extra,
    )


def _run(coro):
    return asyncio.run(coro)


# ---------- Registry ----------

def test_register_duplicate_raises():
    registry = ToolRegistry()
    registry.register(_spec())
    try:
        registry.register(_spec())
        assert False, "重名注册应抛 ValueError"
    except ValueError:
        pass


def test_to_openai_tools_shape():
    registry = ToolRegistry()
    registry.register(_spec())
    tools = registry.to_openai_tools()

    assert tools[0]["type"] == "function"
    fn = tools[0]["function"]
    assert fn["name"] == "echo"
    assert "text" in fn["parameters"]["properties"]


# ---------- Executor ----------

def test_execute_success_and_duration():
    executor = ToolExecutor(ToolRegistry())
    registry = executor._registry
    registry.register(_spec())

    result = _run(executor.execute("echo", {"text": "hi"}))

    assert result.ok
    assert result.content == "hi"
    assert result.duration_ms >= 0


def test_execute_serializes_dict_and_pydantic():
    class Out(BaseModel):
        n: int

    registry = ToolRegistry()
    registry.register(_spec("as_dict", lambda args: {"中文": args.text}))
    registry.register(_spec("as_model", lambda args: Out(n=len(args.text))))
    executor = ToolExecutor(registry)

    assert json.loads(_run(executor.execute("as_dict", {"text": "a"})).content) == {"中文": "a"}
    assert json.loads(_run(executor.execute("as_model", {"text": "ab"})).content) == {"n": 2}


def test_unknown_tool_lists_available():
    registry = ToolRegistry()
    registry.register(_spec())
    result = _run(ToolExecutor(registry).execute("nope", {}))

    assert not result.ok
    assert "echo" in result.error
    assert "nope" in result.error


def test_invalid_args_returns_field_error():
    result = _run(ToolExecutor(ToolRegistry()).execute("echo", {}))
    # 未注册也是一种失败；这里单独测校验路径
    registry = ToolRegistry()
    registry.register(_spec())
    result = _run(ToolExecutor(registry).execute("echo", {}))

    assert not result.ok
    assert "text" in result.error


def test_executor_exception_returns_error_result():
    registry = ToolRegistry()
    registry.register(_spec(executor=lambda args: (_ for _ in ()).throw(RuntimeError("boom"))))
    result = _run(ToolExecutor(registry).execute("echo", {"text": "x"}))

    assert not result.ok
    assert result.error == "工具暂时不可用，请稍后重试。"
    assert "boom" not in result.error


def test_timeout_returns_error():
    async def slow(args):
        await asyncio.sleep(5)

    registry = ToolRegistry()
    registry.register(_spec(executor=slow, timeout=0.01))
    result = _run(ToolExecutor(registry).execute("echo", {"text": "x"}))

    assert not result.ok
    assert "超时" in result.error


def test_retryable_succeeds_on_third_attempt():
    attempts = {"n": 0}

    def flaky(args):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise TimeoutError("超时")  # 仅在工具允许重试时重试
        return "ok"

    registry = ToolRegistry()
    registry.register(_spec(executor=flaky, retryable=True))
    result = _run(ToolExecutor(registry, backoff_base=0).execute("echo", {"text": "x"}))

    assert result.ok and result.content == "ok"
    assert attempts["n"] == 3


def test_non_retryable_tool_fails_once():
    attempts = {"n": 0}

    def flaky(args):
        attempts["n"] += 1
        raise TimeoutError("超时")

    registry = ToolRegistry()
    registry.register(_spec(executor=flaky, retryable=False))
    result = _run(ToolExecutor(registry, backoff_base=0).execute("echo", {"text": "x"}))

    assert not result.ok
    assert attempts["n"] == 1


def test_non_retryable_exception_not_retried():
    attempts = {"n": 0}

    def flaky(args):
        attempts["n"] += 1
        raise ConflictError("资源状态冲突")

    registry = ToolRegistry()
    registry.register(_spec(executor=flaky, retryable=True))
    result = _run(ToolExecutor(registry, backoff_base=0).execute("echo", {"text": "x"}))

    assert not result.ok
    assert attempts["n"] == 1


def test_sync_executor_runs_in_thread():
    def blocking(args):
        return f"sync:{args.text}"

    registry = ToolRegistry()
    registry.register(_spec(executor=blocking))
    result = _run(ToolExecutor(registry).execute("echo", {"text": "x"}))

    assert result.ok and result.content == "sync:x"


# ---------- 图集成 ----------

def _tool_call_llm(*rounds):
    responses = [
        AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": cid}])
        for name, args, cid in rounds
    ]
    responses.append(AIMessage(content="done"))
    return make_llm(responses)


def test_graph_executes_tool_and_emits_events():
    registry = ToolRegistry()
    registry.register(_spec())
    llm = _tool_call_llm(("echo", {"text": "hi"}, "call_1"))
    graph = build_graph(llm, registry)

    async def run():
        return [e async for e in stream_agent(graph, "00000000-0000-0000-0000-000000000002", "hi", UUID("00000000-0000-0000-0000-000000000001"))]

    events = _run(run())
    types = [e["type"] for e in events]

    started = next(e for e in events if e["type"] == "tool_started")
    completed = next(e for e in events if e["type"] == "tool_completed")
    assert started["tool"] == "回显" and completed["ok"] is True
    # 事件不携带参数和原始结果
    assert "text" not in json.dumps(started) and "hi" not in json.dumps(started)
    assert types.index("tool_started") < types.index("tool_completed")
    assert types.index("tool_completed") < types.index("agent_completed")


def test_graph_tool_failures_become_error_tool_messages():
    registry = ToolRegistry()
    registry.register(_spec())
    llm = make_llm([
        AIMessage(content="", tool_calls=[
            {"name": "missing", "args": {}, "id": "c1"},
            {"name": "echo", "args": {}, "id": "c2"},
        ]),
        AIMessage(content="done"),
    ])

    result = _run(build_graph(llm, registry).ainvoke(
        {"messages": [HumanMessage("hi")], "session_id": "s1"}
    ))

    tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert [m.status for m in tool_msgs] == ["error", "error"]
    assert [m.tool_call_id for m in tool_msgs] == ["c2", "c1"]
    assert "参数校验失败" in tool_msgs[0].content
    assert "不存在" in tool_msgs[1].content
    # 失败也要让图跑完，LLM 看到错误后给出最终回答
    assert result["final_response"] == "done"


def test_graph_parallel_tool_calls_keep_order():
    order = []

    async def first(args):
        await asyncio.sleep(0.05)
        order.append("first")
        return "A"

    async def second(args):
        order.append("second")
        return "B"

    registry = ToolRegistry()
    registry.register(_spec("first", first, display_name="一"))
    registry.register(_spec("second", second, display_name="二"))
    llm = make_llm([
        AIMessage(content="", tool_calls=[
            {"name": "first", "args": {"text": "x"}, "id": "c1"},
            {"name": "second", "args": {"text": "x"}, "id": "c2"},
        ]),
        AIMessage(content="done"),
    ])

    result = _run(build_graph(llm, registry).ainvoke(
        {"messages": [HumanMessage("hi")], "session_id": "s1"}
    ))

    tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    # second 先完成，但 ToolMessage 顺序必须与 tool_call 顺序一致
    assert order == ["second", "first"]
    assert [m.content for m in tool_msgs] == ["A", "B"]
    assert [m.tool_call_id for m in tool_msgs] == ["c1", "c2"]


def test_build_graph_without_registry_still_runs():
    llm = make_llm([AIMessage(content="直接回答")])
    result = _run(build_graph(llm).ainvoke(
        {"messages": [HumanMessage("hi")], "session_id": "s1"}
    ))
    assert result["final_response"] == "直接回答"



def test_task_tool_is_rejected_when_requested_with_another_tool():
    calls = []
    registry = ToolRegistry()
    registry.register(_spec("read", lambda args: calls.append("read") or "结果"))
    registry.register(_spec("task", lambda args: calls.append("task") or "完成", permission=ToolPermission.TASK))
    llm = make_llm([
        AIMessage(content="", tool_calls=[
            {"name": "task", "args": {"text": "启动"}, "id": "task-call"},
            {"name": "read", "args": {"text": "读取"}, "id": "read-call"},
        ]),
        AIMessage(content="请确认后重新尝试。"),
    ])
    state = _run(build_graph(llm, registry).ainvoke({
        "messages": [HumanMessage("执行任务并同时读取")], "session_id": "task-isolation",
    }))
    results = {message.name: message for message in state["messages"] if isinstance(message, ToolMessage)}
    assert set(results) == {"task", "read"}
    assert all(message.status == "error" for message in results.values())
    assert all("必须单独调用" in message.content for message in results.values())
    assert calls == []

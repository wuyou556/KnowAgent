"""stream_agent 事件流测试：假模型逐 token 输出，断言转换出的统一事件。"""

from uuid import UUID
import asyncio

from langchain_core.messages import AIMessage
from pydantic import BaseModel

from app.agent.graph import build_graph
from app.agent.service import stream_agent
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSpec
from tests.integration.test_agent.agent_fakes import FailingFakeChatModel, make_llm


def _collect(graph, text: str = "hi") -> list[dict]:
    async def run():
        return [e async for e in stream_agent(graph, "00000000-0000-0000-0000-000000000002", text, UUID("00000000-0000-0000-0000-000000000001"))]
    return asyncio.run(run())


def _deltas(events: list[dict]) -> str:
    return "".join(e["content"] for e in events if e["type"] == "message_delta")


def test_plain_answer_event_sequence():
    events = _collect(build_graph(make_llm([AIMessage(content="你好 世界 再见")])))

    types = [e["type"] for e in events]
    assert types[0] == "agent_started"
    assert types[-1] == "agent_completed"
    # 确实是逐 token 推送，而不是一次性整段
    assert types.count("message_delta") > 1
    assert _deltas(events) == "你好 世界 再见"
    assert events[-1]["final_response"] == "你好 世界 再见"


def test_tool_round_emits_no_empty_delta_and_no_tool_output():
    llm = make_llm([
        AIMessage(content="", tool_calls=[{"name": "echo", "args": {}, "id": "call_1"}]),
        AIMessage(content="done"),
    ])

    class EmptyArgs(BaseModel):
        pass

    registry = ToolRegistry()
    registry.register(ToolSpec(
        name="echo", description="回显", args_schema=EmptyArgs, executor=lambda args: "tool output",
    ))
    events = _collect(build_graph(llm, registry))

    assert [e["type"] for e in events if e["type"].startswith("tool_")] == [
        "tool_started", "tool_completed",
    ]
    deltas = [e for e in events if e["type"] == "message_delta"]
    assert all(d["content"] for d in deltas)
    # messages 流里也会出现 tools 节点写入的 ToolMessage（content="tool output"，无 tag），
    # 必须靠 tag 过滤挡掉，不能当成回答推给前端
    assert _deltas(events) == "done"
    assert events[-1] == {"type": "agent_completed", "final_response": "done"}


def test_llm_failure_becomes_agent_error_event():
    llm = FailingFakeChatModel(messages=iter([]), calls=[], bound_tools=[])
    events = _collect(build_graph(llm))

    assert events[0]["type"] == "agent_started"
    assert events[-1]["type"] == "agent_error"
    assert "upstream 503" not in events[-1]["message"]
    assert not any(e["type"] == "agent_completed" for e in events)


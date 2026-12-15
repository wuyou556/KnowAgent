"""Main Agent Graph 骨架测试：用假模型跑通 agent → tools → agent 循环，不调真实 API。"""

import asyncio
from uuid import uuid4

import pytest

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from app.agent.context import AgentContext
from app.agent.graph import build_graph
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSpec
from tests.integration.test_agent.agent_fakes import make_llm as _make_llm


class EmptyArgs(BaseModel):
    pass


def _registry(*names):
    registry = ToolRegistry()
    for name in names:
        registry.register(ToolSpec(
            name=name, description=name, args_schema=EmptyArgs, executor=lambda args: "ok",
        ))
    return registry


def _run(graph, text: str = "hi", **extra):
    return asyncio.run(
        graph.ainvoke({"messages": [HumanMessage(text)], "session_id": "s1", **extra})
    )


def test_tool_loop_message_order():
    llm = _make_llm([
        AIMessage(content="", tool_calls=[{"name": "echo", "args": {}, "id": "call_1"}]),
        AIMessage(content="done"),
    ])
    result = _run(build_graph(llm, _registry("echo")))

    msgs = result["messages"]
    assert [type(m) for m in msgs] == [HumanMessage, AIMessage, ToolMessage, AIMessage]
    assert msgs[1].tool_calls[0]["id"] == "call_1"
    assert msgs[2].tool_call_id == "call_1"
    assert msgs[2].name == "echo"
    assert msgs[2].status == "success"
    assert result["final_response"] == "done"


def test_system_prompt_not_in_state_but_sent_to_llm():
    llm = _make_llm([
        AIMessage(content="", tool_calls=[{"name": "echo", "args": {}, "id": "call_1"}]),
        AIMessage(content="done"),
    ])
    result = _run(build_graph(llm, _registry("echo")))

    assert "system_prompt" not in result
    assert not any(isinstance(m, SystemMessage) for m in result["messages"])
    # 两次 LLM 调用（工具前、工具后），每次都恰好以一条 SystemMessage 开头
    assert len(llm.calls) == 2
    assert llm.calls[1][:len(llm.calls[0])] == llm.calls[0]
    for call in llm.calls:
        assert isinstance(call[0], SystemMessage)
        assert sum(isinstance(m, SystemMessage) for m in call) == 1


def test_no_tool_call_goes_straight_to_post_process():
    llm = _make_llm([AIMessage(content="直接回答")])
    result = _run(build_graph(llm))

    assert [type(m) for m in result["messages"]] == [HumanMessage, AIMessage]
    assert result["final_response"] == "直接回答"
    assert len(llm.calls) == 1


def test_multiple_tool_calls_each_get_tool_message():
    llm = _make_llm([
        AIMessage(content="", tool_calls=[
            {"name": "a", "args": {}, "id": "call_a"},
            {"name": "b", "args": {}, "id": "call_b"},
        ]),
        AIMessage(content="done"),
    ])
    result = _run(build_graph(llm, _registry("a", "b")))

    tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert [m.tool_call_id for m in tool_msgs] == ["call_a", "call_b"]
    assert all(m.status == "success" for m in tool_msgs)


def test_tool_call_count_reset_each_turn():
    llm = _make_llm([AIMessage(content="ok")])
    # 模拟上一轮遗留的计数，新一轮入口应清零
    result = _run(build_graph(llm), tool_call_count=5)

    assert result["tool_call_count"] == 0


def test_tools_are_bound_to_llm():
    class EchoArgs(BaseModel):
        text: str

    registry = ToolRegistry()
    registry.register(ToolSpec(
        name="echo", description="原样返回", args_schema=EchoArgs, executor=lambda a: a.text,
    ))
    llm = _make_llm([AIMessage(content="ok")])
    _run(build_graph(llm, registry))

    assert llm.bound_tools[0]["function"]["name"] == "echo"



@pytest.mark.parametrize("attachment_text", [None, "附件样例正文"])
def test_attachment_changes_prefix_only_at_its_user_message(attachment_text):
    llm = _make_llm([
        AIMessage(content="首轮回答"),
        AIMessage(content="", tool_calls=[{"name": "echo", "args": {}, "id": "call_1"}]),
        AIMessage(content="附件轮回答"),
        AIMessage(content="末轮回答"),
    ])
    graph = build_graph(llm, _registry("echo"), checkpointer=InMemorySaver())
    session_id, user_id = uuid4(), uuid4()
    config = {"configurable": {"thread_id": str(session_id)}}
    attachment = AgentContext(
        user_id=user_id, session_id=session_id, attachment_name="笔记.md",
        attachment_object_key="笔记引用", attachment_text=attachment_text,
    )

    async def run():
        for text, context in [("首轮问题", None), ("附件轮问题", attachment), ("末轮问题", None)]:
            await graph.ainvoke(
                {"messages": [HumanMessage(text)], "session_id": str(session_id)},
                config=config, context=context,
            )
        return (await graph.aget_state(config)).values

    state = asyncio.run(run())
    first, attachment_call, after_tool, final = llm.calls
    assert attachment_call[:len(first)] == first
    assert after_tool[:len(attachment_call)] == attachment_call
    assert final[:3] == attachment_call[:3]
    assert "笔记.md" in attachment_call[3].text
    assert (attachment_text or "暂不可用") in attachment_call[3].text
    assert final[3].text == "附件轮问题"
    assert "system_prompt" not in state
    assert [m.text for m in state["messages"] if isinstance(m, HumanMessage)] == [
        "首轮问题", "附件轮问题", "末轮问题",
    ]

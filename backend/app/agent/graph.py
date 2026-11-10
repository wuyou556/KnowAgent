import asyncio
from typing import Literal

from langchain_core.messages import ToolMessage, AIMessage, SystemMessage
from langgraph.graph import StateGraph, START, END
from langgraph.config import get_stream_writer

from app.agent.state import AgentState
from app.tools.executor import ToolExecutor
from app.tools.registry import ToolRegistry

# 只打在主 Agent 的 LLM 上，service 层据此过滤流式 token，
# 避免子图 / 工具内部的 LLM 输出混进回答
MAIN_AGENT_TAG = "main-agent"

def build_graph(llm, registry: ToolRegistry | None = None):

    registry = registry or ToolRegistry()
    tools = registry.to_openai_tools()
    executor = ToolExecutor(registry)

    if tools:
        llm = llm.bind_tools(tools)
    llm = llm.with_config(tags=[MAIN_AGENT_TAG])

    #  -- 节点 --
    def load_context(state: AgentState):
        # 计数是「单轮」限制，每轮入口重置，否则多轮对话会累加
        return {"tool_call_count": 0}

    def prepare_messages(state: AgentState):
        return {"system_prompt": "你是专业的笔记管理助手"}

    async def agent(state: AgentState):
        # system prompt 只在调用时临时拼接，不写进 messages：
        # messages 是追加 reducer，写进去会在每轮对话重复堆积，持久化历史时也会混进去
        messages = state["messages"]
        if system_prompt := state.get("system_prompt"):
            messages = [SystemMessage(system_prompt), *messages]
        response = await llm.ainvoke(messages)
        return {"messages": [response]}

    def validate_tool_calls(state: AgentState) -> dict:
        return {}

    async def run_tools(state: AgentState) -> dict:
        last = state["messages"][-1]
        writer = get_stream_writer()

        async def run_one(tc) -> ToolMessage:
            spec = registry.get(tc["name"])
            display = spec.display_name if spec and spec.display_name else tc["name"]

            writer({"type": "tool_started", "tool": display, "call_id": tc["id"]})
            result = await executor.execute(tc["name"], tc["args"])
            writer({"type": "tool_completed", "tool": display, "call_id": tc["id"], "ok": result.ok})

            if result.ok:
                return ToolMessage(
                    content=result.content,
                    tool_call_id=tc["id"],
                    name=tc["name"],
                )
            return ToolMessage(
                content=f"工具执行失败：{result.error}",
                tool_call_id=tc["id"],
                name=tc["name"],
                status="error",
            )

        tool_messages = await asyncio.gather(*[run_one(tc) for tc in last.tool_calls])
        return {"messages": list(tool_messages)}

    def post_process(state: AgentState) -> dict:
        return {"final_response": state["messages"][-1].text}

    #  --  条件路由  --
    def should_continue(state: AgentState) -> Literal["tools", "post_process"]:
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and last.tool_calls:
            return "tools"
        return "post_process"

    # --  构建图  --
    builder = StateGraph(AgentState)

    builder.add_node("load_context", load_context)
    builder.add_node("prepare_messages", prepare_messages)
    builder.add_node("agent", agent)
    builder.add_node("validate_tool_calls", validate_tool_calls)
    builder.add_node("tools", run_tools)
    builder.add_node("post_process", post_process)

    builder.add_edge(START, "load_context")
    builder.add_edge("load_context", "prepare_messages")
    builder.add_edge("prepare_messages", "agent")

    builder.add_conditional_edges(
        "agent",
        should_continue,
        {"tools": "validate_tool_calls", "post_process": "post_process"}
    )

    builder.add_edge("validate_tool_calls", "tools")
    builder.add_edge("tools", "agent")
    builder.add_edge("post_process", END)

    return builder.compile()

import logging
from typing import AsyncIterator
from uuid import UUID
from app.agent.context import AgentContext

from app.agent.graph import MAIN_AGENT_TAG

logger = logging.getLogger(__name__)


async def stream_agent(graph, session_id: str, user_input: str, user_id: UUID) -> AsyncIterator[dict]:
    """执行一轮 Agent，把 LangGraph 的流事件转换成前端可消费的统一事件。"""
    yield {"type": "agent_started"}

    input_state = {
        "session_id": session_id,
        "messages": [{"role": "user", "content": user_input}],
    }

    config = {"configurable": {"thread_id": f"{user_id}:{session_id}"}}
    context = AgentContext(user_id=user_id, session_id=UUID(session_id))

    try:
        # version="v2"：每个 part 是 {"type", "ns", "data"} 的 dict，
        async for part in graph.astream(
            input_state,
            config=config,
            context=context,
            stream_mode=["messages", "updates", "custom"],
            version="v2",
        ):
            if part["type"] == "messages":
                msg_chunk, metadata = part["data"]
                # 只转发主 Agent LLM 的 token；tool call 轮次 content 为空，自然被过滤
                content = msg_chunk.text
                if MAIN_AGENT_TAG in metadata.get("tags", []) and content:
                    yield {"type": "message_delta", "content": content}

            elif part["type"] == "updates":
                for node_name, node_output in part["data"].items():
                    if node_name == "post_process" and node_output:
                        yield {
                            "type": "agent_completed",
                            "final_response": node_output.get("final_response", ""),
                        }

            elif part["type"] == "custom":
                yield part["data"]

    except Exception as e:
        # 流已开始，异常不能再抛给 HTTP 层，只能作为事件发出去
        logger.exception("agent 执行失败 session_id=%s", session_id)
        yield {"type": "agent_error", "message": "智能体执行失败，请稍后重试"}

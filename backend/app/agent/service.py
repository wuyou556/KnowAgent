import logging
from typing import AsyncIterator
from uuid import UUID

from app.agent.context import AgentContext
from app.agent.graph import MAIN_AGENT_TAG

logger = logging.getLogger(__name__)


async def stream_agent(
    graph,
    session_id: str,
    user_input: str,
    user_id: UUID | None = None,
    attachment=None,
) -> AsyncIterator[dict]:
    """执行一轮 Agent，把 LangGraph 流事件转换成前端可消费的统一事件。"""
    yield {"type": "agent_started"}

    input_state = {
        "session_id": session_id,
        "messages": [{"role": "user", "content": user_input}],
    }

    # 旧版无用户认证兼容部分
    legacy_call = user_id is None
    user_id = user_id or UUID("00000000-0000-0000-0000-000000000000")
    thread_id = session_id if legacy_call else f"{user_id}:{session_id}"
    config = {"configurable": {"thread_id": thread_id}}
    try:
        context_session_id = UUID(session_id)
    except ValueError:
        context_session_id = UUID("00000000-0000-0000-0000-000000000000")
    context = AgentContext(
        user_id=user_id,
        session_id=context_session_id,
        message_id=getattr(attachment, "message_id", None) if attachment else None,
        attachment_name=attachment.filename if attachment else None,
        attachment_object_key=attachment.object_key if attachment else None,
        document_import_graph=getattr(graph, "document_import_graph", None),
        attachment_size=attachment.size if attachment else None,
        attachment_text=getattr(attachment, "model_text", None),
    )

    try:
        # version="v2"：每个 part 是包含 type、ns、data 的字典。
        async for part in graph.astream(
            input_state,
            config=config,
            context=context,
            stream_mode=["messages", "updates", "custom"],
            version="v2",
        ):
            if part["type"] == "messages":
                msg_chunk, metadata = part["data"]
                # 只转发主 Agent LLM 的 token，工具调用轮次的正文为空。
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

    except Exception:
        # 流已开始，异常不能再抛给 HTTP 层，只能作为事件发出去。
        logger.exception("Agent 执行失败：session_id=%s", session_id)
        yield {"type": "agent_error", "message": "智能体执行失败，请稍后重试"}

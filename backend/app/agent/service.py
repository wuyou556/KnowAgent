import logging
from contextlib import aclosing
from typing import AsyncIterator
from uuid import UUID

from langchain_core.messages import HumanMessage, RemoveMessage

from app.agent.context import AgentContext
from app.agent.graph import MAIN_AGENT_TAG
from app.exceptions import ImageAttachmentError, PdfAttachmentError
from app.services.chat_image import image_content_parts
from app.services.chat_pdf import pdf_content_parts

logger = logging.getLogger(__name__)


async def compact_agent_context(graph, user_id: UUID, session_id: UUID) -> dict:
    """执行手动压缩，不向图输入聊天消息。"""
    state = await graph.ainvoke(
        {"session_id": str(session_id)},
        config={"configurable": {"thread_id": f"{user_id}:{session_id}"}},
        context=AgentContext(user_id=user_id, session_id=session_id, compact_requested=True),
        durability="sync" if getattr(graph, "checkpointer", None) else None,
    )
    status = state.get("context_compaction_status")
    if status == "failed":
        return {"type": "agent_error", "code": "AGENT_CONTEXT_COMPACTION_FAILED"}
    messages = {
        "compacted": "上下文已压缩。",
        "partial": "上下文已完成部分整理，剩余内容可稍后重试。",
        "unchanged": "暂无可压缩内容。",
    }
    return {"type": "agent_completed", "final_response": messages[status]}


async def stream_agent(
    graph,
    session_id: str,
    user_input: str,
    user_id: UUID | None = None,
    attachment=None,
    retry_pdf: bool = False,
    *,
    summary_loader=None,
) -> AsyncIterator[dict]:
    """执行一轮 Agent，把 LangGraph 流事件转换成前端可消费的统一事件。"""
    yield {"type": "agent_started"}

    image_url = getattr(attachment, "model_image_url", None)
    content = image_content_parts(user_input, attachment.attachment_id) if image_url else user_input
    pdf_id = getattr(attachment, "model_pdf_id", None)
    user_message = {"role": "user", "content": content}
    if pdf_id:
        user_message["content"] = pdf_content_parts(user_input, attachment.attachment_id)
        user_message["id"] = str(attachment.message_id)
    input_state = {"session_id": session_id, "messages": [user_message]}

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
        attachment_source_type=getattr(attachment, "source_type", None),
        attachment_object_key=attachment.object_key if attachment else None,
        document_import_graph=getattr(graph, "document_import_graph", None),
        attachment_size=attachment.size if attachment else None,
        attachment_text=getattr(attachment, "model_text", None),
        attachment_image_url=image_url,
        attachment_pdf_id=pdf_id,
        load_summary_batch=summary_loader,
    )

    terminal_event = None
    try:
        if retry_pdf:
            checkpoint = await graph.aget_state(config)
            messages = checkpoint.values.get("messages", [])
            for index, message in enumerate(messages):
                if message.id != user_message["id"]:
                    continue
                tail = messages[index + 1:]
                if any(isinstance(item, HumanMessage) for item in tail):
                    raise PdfAttachmentError("会话已开始新的对话轮次，请重新发送这份 PDF")
                input_state["messages"] = [
                    *(RemoveMessage(id=item.id) for item in tail), user_message,
                ]
                break
        # version="v2"：每个 part 是包含 type、ns、data 的字典。
        async with aclosing(graph.astream(
            input_state,
            config=config,
            context=context,
            stream_mode=["messages", "updates", "custom"],
            version="v2",
            durability="sync" if getattr(graph, "checkpointer", None) else None,
        )) as parts:
            async for part in parts:
                if part["type"] == "messages":
                    msg_chunk, metadata = part["data"]
                    # 只转发主 Agent LLM 的 token，工具调用轮次的正文为空。
                    content = msg_chunk.text
                    if MAIN_AGENT_TAG in metadata.get("tags", []) and content:
                        yield {"type": "message_delta", "content": content}

                elif part["type"] == "updates":
                    for node_name, node_output in part["data"].items():
                        if node_name in {"tools", "prepare_model_context"} and node_output and node_output.get("error_info"):
                            terminal_event = {
                                "type": "agent_error", "code": node_output.get("error_code") or ImageAttachmentError.code,
                                "message": node_output["error_info"],
                            }
                        if node_name == "post_process" and node_output:
                            terminal_event = {
                                "type": "agent_completed",
                                "final_response": node_output.get("final_response", ""),
                            }

                elif part["type"] == "custom":
                    yield part["data"]
        if terminal_event is not None:
            yield terminal_event

    except (ImageAttachmentError, PdfAttachmentError) as exc:
        yield {"type": "agent_error", "code": exc.code, "message": exc.message}
    except Exception as exc:
        # 图文请求的第三方异常可能含原件或远端标识，仅记录异常类型。
        if context.attachment_image_url or context.history_image_urls or pdf_id or context.history_pdf_files:
            logger.error("Agent 图文请求失败：会话=%s，异常类型=%s", session_id, type(exc).__name__)
        else:
            logger.exception("Agent 执行失败：session_id=%s", session_id)
        yield {"type": "agent_error", "message": "智能体执行失败，请稍后重试"}

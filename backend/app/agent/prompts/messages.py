"""组装发送给主 Agent 模型的请求消息。"""

import json
from collections.abc import Sequence

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent.context import AgentContext
from app.agent.state import ContextSummary


def format_context_summary(summary: ContextSummary) -> str:
    return json.dumps({"摘要": summary["text"], "可回读的工具结果引用": summary["references"]}, ensure_ascii=False)


def build_model_messages(
    system_message: SystemMessage,
    history: Sequence[BaseMessage],
    context: AgentContext | None,
    *,
    summary: ContextSummary | None = None,
) -> list[BaseMessage]:
    """保留历史顺序，仅在模型请求的副本中装入附件数据。"""
    messages = list(history)
    # 检查点保留图片引用，仅在发给模型的消息副本中装入原图。
    last_user = next((i for i in range(len(messages) - 1, -1, -1) if isinstance(messages[i], HumanMessage)), -1)
    for index, message in enumerate(messages):
        if not isinstance(message, HumanMessage) or not isinstance(message.content, list):
            continue
        if any(isinstance(part, dict) and part.get("type") == "pdf" for part in message.content):
            note = "" if index == last_user and context and context.attachment_pdf_id else "\n\n此消息包含一份历史 PDF。"
            messages[index] = message.model_copy(update={"content": f"{message.text}{note}"})
            continue
        if not any(isinstance(part, dict) and part.get("type") == "image" for part in message.content):
            continue
        if index == last_user and context is not None and context.attachment_image_url:
            label = json.dumps({"文件名": context.attachment_name}, ensure_ascii=False)
            messages[index] = message.model_copy(update={"content": [
                {"type": "text", "text": f"{message.text}\n\n当前图片附件：{label}"},
                {"type": "image_url", "image_url": {"url": context.attachment_image_url}},
            ]})
        else:
            text = message.text
            messages[index] = message.model_copy(update={"content": f"{text}\n\n此消息包含一张历史图片。"})

    if context is not None and context.history_image_urls:
        # 每次模型请求只带上本轮最近一次读取的历史图片。
        for index in range(len(messages) - 1, last_user, -1):
            message = messages[index]
            if isinstance(message, ToolMessage) and message.tool_call_id in context.history_image_urls:
                messages[index] = message.model_copy(update={"content": [
                    {"type": "text", "text": message.text},
                    {"type": "image_url", "image_url": {"url": context.history_image_urls[message.tool_call_id]}},
                ]})
                break

    if (
        last_user >= 0 and context and context.attachment_object_key
        and not (context.attachment_image_url or context.attachment_pdf_id)
    ):
        source_label = {"pdf": "PDF 附件", "image": "图片附件"}.get(context.attachment_source_type, "文本附件")
        attachment = {"文件名": context.attachment_name, "类型": source_label}
        if context.attachment_text is None:
            attachment["正文状态"] = "暂不可用"
        else:
            attachment["正文"] = context.attachment_text
        message = messages[last_user]
        payload = json.dumps(attachment, ensure_ascii=False)
        messages[last_user] = message.model_copy(update={"content": f"{message.text}\n\n当前附件：{payload}"})
    if context is not None and last_user >= 0:
        pdf_files = []
        if context.attachment_pdf_id:
            pdf_files.append((context.attachment_name, context.attachment_pdf_id))
        if context.history_pdf_files:
            for message in reversed(messages[last_user + 1:]):
                if isinstance(message, ToolMessage) and message.tool_call_id in context.history_pdf_files:
                    pdf = context.history_pdf_files[message.tool_call_id]
                    if pdf[1] != context.attachment_pdf_id:
                        pdf_files.append(pdf)
                    break
        if pdf_files:
            # 文件引用只在本轮用户消息的模型请求副本中有效。
            user_message = messages[last_user]
            parts = list(user_message.content) if isinstance(user_message.content, list) else [
                {"type": "text", "text": user_message.text},
            ]
            for filename, file_id in pdf_files:
                label = json.dumps({"文件名": filename}, ensure_ascii=False)
                parts.extend([
                    {"type": "text", "text": f"本轮提供的 PDF：{label}"},
                    {"type": "file", "file_id": file_id},
                ])
            messages[last_user] = user_message.model_copy(update={"content": parts})
    prefix: list[BaseMessage] = [system_message]
    if summary:
        prefix.append(HumanMessage(f"以下是已压缩的会话历史资料，请结合原始消息继续当前对话。\n{format_context_summary(summary)}"))
    return [*prefix, *messages]

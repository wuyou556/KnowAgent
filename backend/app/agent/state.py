from typing import NotRequired, TypedDict

from langchain_core.messages import ToolCall, ToolMessage
from langgraph.graph import MessagesState


class ContextSummary(TypedDict):
    text: str
    first_message_id: str
    through_message_id: str
    version: int
    references: list[str]


class AgentState(MessagesState):
    session_id: str
    # 本轮计数，load_context 每轮重置为 0
    tool_call_count: NotRequired[int]
    final_response: NotRequired[str]
    error_info: NotRequired[str]
    error_code: NotRequired[str]
    context_summary: NotRequired[ContextSummary]
    context_compaction_status: NotRequired[str]
    context_blocked_turn_ids: NotRequired[list[str]]
    summarize_conversation: NotRequired[bool]
    # validate 写入、tools 消费后清空的临时字段
    pending_tool_calls: NotRequired[list[ToolCall]]
    rejected_tool_messages: NotRequired[list[ToolMessage]]

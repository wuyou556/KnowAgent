from typing import NotRequired

from langchain_core.messages import ToolCall, ToolMessage
from langgraph.graph import MessagesState

class AgentState(MessagesState):
    session_id: str
    system_prompt: NotRequired[str]
    # 本轮计数，load_context 每轮重置为 0
    tool_call_count: NotRequired[int]
    final_response: NotRequired[str]
    error_info: NotRequired[str]
    # 当前激活的 Skill 标识
    active_skills: list[str]
    # 当前会话已加载的 Skill 标识
    loaded_skills: dict[str, str]
    # validate 写入、tools 消费后清空的临时字段
    pending_tool_calls: NotRequired[list[ToolCall]]
    rejected_tool_messages: NotRequired[list[ToolMessage]]

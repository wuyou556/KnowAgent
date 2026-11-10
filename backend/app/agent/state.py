from typing import NotRequired
from langgraph.graph import MessagesState

class AgentState(MessagesState):
    session_id: str
    system_prompt: NotRequired[str]
    tool_call_count: NotRequired[int]   # 本轮计数，load_context 每轮重置为 0
    final_response: NotRequired[str]
    error_info: NotRequired[str]

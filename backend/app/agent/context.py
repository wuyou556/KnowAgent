"""由服务端构造的单次智能体运行上下文。"""
from dataclasses import dataclass
from uuid import UUID

@dataclass(frozen=True)
class AgentContext:
    user_id: UUID
    session_id: UUID

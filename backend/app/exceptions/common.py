"""跨模块使用的业务异常。"""


class KnowAgentError(Exception):
    """业务规则拒绝操作时使用的基类。"""

    code = "UNKNOWN"

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class NotFoundError(KnowAgentError):
    """业务资源不存在。"""

    code = "NOT_FOUND"


class ConflictError(KnowAgentError):
    """操作与业务资源的当前状态冲突。"""

    code = "CONFLICT"


class AgentSessionBusyError(ConflictError):
    """会话已有执行中的智能体任务。"""

    code = "AGENT_SESSION_BUSY"

    def __init__(self):
        super().__init__("会话正在处理上一轮，请稍后重试")

from app.exceptions.common import KnowAgentError, NotFoundError


class ContextBudgetError(KnowAgentError):
    """受保护的内容仍然超出模型输入预算。"""

    code = "AGENT_CONTEXT_LIMIT"

    def __init__(self):
        super().__init__("当前上下文仍超出输入上限，请缩短消息、减少附件，或开启新会话。")

class DraftNotFoundError(NotFoundError):
    """笔记草稿未找到"""
    code = "DRAFT_NOT_FOUND"

    # 抛出统一message进行信息脱敏
    def __init__(self):
        super().__init__("草稿不存在")

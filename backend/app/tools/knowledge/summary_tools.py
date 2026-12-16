"""为主智能体提供总结当前会话的意图入口。"""

from pydantic import BaseModel, ConfigDict

from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec

SUMMARY_TOOL = "summarize_conversation"


class SummarizeConversationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


async def summarize_conversation(args: SummarizeConversationArgs, context) -> str:
    return "已选择当前会话的增量总结流程。"


def register_summary_tool(registry: ToolRegistry) -> None:
    registry.register(ToolSpec(
        name=SUMMARY_TOOL,
        description="仅在用户明确要求总结当前会话或回顾刚才对话时调用。它不读取附件，也不会生成草稿或入库。总结某份文档、某条回答或粘贴文本时不要调用。",
        args_schema=SummarizeConversationArgs,
        executor=summarize_conversation,
        display_name="总结当前会话",
        permission=ToolPermission.TASK,
        requires_context=True,
        timeout=5,
        retryable=False,
    ))

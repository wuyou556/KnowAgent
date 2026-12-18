"""仅从当前会话按页回读外置工具原文。"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agent.context import AgentContext
from app.config.agent import get_agent_settings
from app.services.context_results import ContextResultStore
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolPermission, ToolSpec


READ_CONTEXT_RESULT = "read_context_result"


class ReadContextResultArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference_id: UUID = Field(description="工具消息或历史摘要中给出的外置结果引用。")
    offset: int = Field(default=0, ge=0, description="正文的字符偏移量，后续页使用返回的下一位置。")


async def read_context_result(args: ReadContextResultArgs, context: AgentContext) -> dict:
    settings = get_agent_settings()
    return await ContextResultStore(context).read(args.reference_id, args.offset, settings.AGENT_CONTEXT_OFFLOAD_READ_MAX_CHARS)


def register_context_tools(registry: ToolRegistry) -> None:
    registry.register(ToolSpec(
        name=READ_CONTEXT_RESULT, display_name="读取外置工具结果",
        description="需要核对历史工具结果时，按引用分页读取当前会话保存的原文。",
        args_schema=ReadContextResultArgs, executor=read_context_result,
        permission=ToolPermission.READ, requires_context=True,
    ))

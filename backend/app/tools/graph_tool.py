from typing import Any, Callable, TypeVar

from langchain_core.runnables import Runnable
from pydantic import BaseModel

from app.tools.schemas import ToolPermission, ToolSpec

ArgsT = TypeVar("ArgsT", bound=BaseModel)
GraphInputT = TypeVar("GraphInputT")
GraphOutputT = TypeVar("GraphOutputT")


def make_graph_tool(
    *,
    name: str,
    description: str,
    args_schema: type[ArgsT],
    graph: Runnable[GraphInputT, GraphOutputT],
    input_mapper: Callable[[ArgsT], GraphInputT],
    output_mapper: Callable[[GraphOutputT], str | dict[str, Any] | BaseModel],
    permission: ToolPermission = ToolPermission.READ,
    display_name: str = "",
    timeout: float = 30.0,
) -> ToolSpec:
    """把编译后的子图封装成 ToolSpec，复用现有工具执行链。

    两个 mapper 只负责工具参数、子图 State 和工具结果之间的转换。
    参数校验、结果序列化、超时和异常处理统一由 ToolExecutor 负责。
    子图可能包含多步操作，默认不重跑整个子图。
    """
    async def _executor(validated_args: ArgsT) -> str | dict[str, Any] | BaseModel:
        graph_input = input_mapper(validated_args)
        graph_state = await graph.ainvoke(graph_input)
        return output_mapper(graph_state)

    return ToolSpec(
        name=name,
        description=description,
        args_schema=args_schema,
        executor=_executor,
        permission=permission,
        display_name=display_name or name,
        retryable=False,
        timeout=timeout,
    )

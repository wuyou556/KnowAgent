"""PostgreSQL Checkpointer：一次应用生命周期持有一个连接。"""

from contextlib import AsyncExitStack, asynccontextmanager
from typing import AsyncGenerator

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.conninfo import make_conninfo

from app.config.agent import CheckpointSettings


@asynccontextmanager
async def open_checkpointer(settings: CheckpointSettings) -> AsyncGenerator[AsyncPostgresSaver, None]:
    # 不受进程环境默认值影响：只允许框架的安全类型，禁用 pickle 回退。
    serde = JsonPlusSerializer(allowed_msgpack_modules=None, pickle_fallback=False)
    async with AsyncExitStack() as stack:
        try:
            conninfo = make_conninfo(
                settings.AGENT_CHECKPOINT_DATABASE_URL,
                connect_timeout=settings.AGENT_CHECKPOINT_CONNECT_TIMEOUT,
            )
            saver = await stack.enter_async_context(
                AsyncPostgresSaver.from_conn_string(conninfo, serde=serde)
            )
            await saver.setup()
        except Exception as exc:
            # 启动失败即退出，不回退内存；异常正文可能含连接串，避免泄露凭据。
            raise RuntimeError(
                f"Agent PostgreSQL Checkpointer 初始化失败（{type(exc).__name__}）。"
                "请检查 AGENT_CHECKPOINT_DATABASE_URL、数据库可用性及建表权限。"
                "Windows 请通过 python -m app.main 启动以使用 Selector 事件循环。"
            ) from None
        yield saver

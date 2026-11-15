import asyncio
import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.config import get_settings
from app.agent.checkpointer import open_checkpointer
from app.agent.graph import build_graph
from app.llm.client import create_chat_model
from app.api.v1 import api_router
from app.exceptions import (KnowAgentError, ConflictError, DuplicateError, LLMError, LLMOutputError,
                             NotFoundError, StorageError, ValidationError)

settings = get_settings()

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with open_checkpointer(settings) as checkpointer:
        graph = build_graph(create_chat_model(), checkpointer=checkpointer)
        app.state.agent_checkpointer = checkpointer
        app.state.agent_graph = graph
        try:
            yield
        finally:
            # 先撤下 Graph，再退出 Checkpointer 上下文关闭连接。
            del app.state.agent_graph
            del app.state.agent_checkpointer


app = FastAPI(
    title=settings.APP_NAME,
    debug=settings.DEBUG,
    lifespan=lifespan,
)

# CORS 配置（开发环境允许所有来源）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.DEBUG else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册 API 路由
app.include_router(api_router, prefix="/api/v1")


@app.get("/")
async def root():
    """根路径"""
    return {"message": "LearnAgent API is running"}


@app.get("/health")
async def health_check():
    """健康检查端点"""
    return {"status": "ok"}

# 异常处理
_STATUS_MAP = {
    ConflictError: 409,
    ValidationError: 400,
    DuplicateError: 409,
    NotFoundError: 404,
    StorageError: 500,
    LLMError: 502,
    LLMOutputError: 422,
}

def _resolve_status(exc: KnowAgentError) -> int:
    for exc_type, status in _STATUS_MAP.items():
        if isinstance(exc, exc_type):
            return status
    return 500

# 业务异常handler
@app.exception_handler(KnowAgentError)
async def knowagent_error_handler(request: Request, exc: KnowAgentError):
    status = _resolve_status(exc)
    # 可重试 = 临时故障（磁盘、上游 LLM），值得 warning；
    # 不可重试基本是客户端输入问题，info 即可，别淹没真正的问题。
    if exc.retryable:
        logger.warning(
            "业务异常 code=%s path=%s %s", exc.code, request.url.path, exc.message
        )
    else:
        logger.info(
            "业务异常 code=%s path=%s %s", exc.code, request.url.path, exc.message
        )
    body = {
        "success": False,
        "error_code": exc.code,
        "message": exc.message
    }
    if isinstance(exc, DuplicateError):
        body["existing_filename"] = exc.existing_filename

    if exc.retryable:
        logger.warning("业务异常 code=%s path=%s %s", exc.code, request.url.path, exc.message)
    else:
        logger.info("业务异常 code=%s path=%s %s", exc.code, request.url.path, exc.message)

    return JSONResponse(status_code=status, content=body)

# 兜底handler
@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    logger.exception(
        "unhandled_error method=%s path=%s",
        request.method,
        request.url.path,
    )
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error_code": "INTERNAL_ERROR",
            "message": "服务器内部错误",
        },
    )

if __name__ == "__main__":
    if sys.platform == "win32":
        # psycopg 的异步连接不支持 Windows 默认的 ProactorEventLoop。
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)

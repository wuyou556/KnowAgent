import asyncio
import logging
import sys
from contextlib import AsyncExitStack, asynccontextmanager

from app.config.langsmith import load_langsmith_environment
from app.config.logging import RequestLoggingMiddleware, application_logging

load_langsmith_environment()

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from urllib.parse import urlsplit
from app.config.agent import get_checkpoint_settings
from app.config.base import get_app_settings, get_auth_settings
from app.config.document_import import get_document_import_settings, get_mineru_settings
from app.config.models import get_chat_model_settings, get_vlm_settings
from app.agent.checkpointer import open_checkpointer
from app.bootstrap.agent import build_agent_runtime
from app.llm.client import create_knowledge_organizer_model
from app.services.agent_runs import AgentRunManager, agent_process_guard
from app.services.document_parsing.document_parser import DocumentParser
from app.services.document_parsing.mineru_parser import MinerUParser
from app.services.document_parsing.vlm_parser import VLMParser
from app.workflows.knowledge_import.graph import build_knowledge_import_graph
from app.api.v1 import api_router
from app.exceptions import KnowAgentError, ConflictError, DuplicateError, NotFoundError

app_settings = get_app_settings()
auth_settings = get_auth_settings()

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        stack.enter_context(application_logging())
        stack.enter_context(agent_process_guard())
        checkpointer = await stack.enter_async_context(open_checkpointer(get_checkpoint_settings()))
        graph = build_agent_runtime(checkpointer)
        import_graph = build_knowledge_import_graph(
            checkpointer=checkpointer, model_factory=create_knowledge_organizer_model,
            document_parser=DocumentParser(
                MinerUParser(get_mineru_settings(), get_document_import_settings()),
                VLMParser(get_vlm_settings(), get_document_import_settings(),),
            ),
        )
        graph.document_import_graph = import_graph
        runs = AgentRunManager(graph)
        runs.recover()
        app.state.agent_checkpointer = checkpointer
        app.state.agent_graph = graph
        app.state.document_import_graph = import_graph
        app.state.agent_runs = runs
        try:
            yield
        finally:
            # 先停止后台运行，再关闭检查点连接。
            await runs.close()
            del app.state.agent_runs
            del app.state.document_import_graph
            del app.state.agent_graph
            del app.state.agent_checkpointer


app = FastAPI(
    title=app_settings.APP_NAME,
    debug=app_settings.DEBUG,
    lifespan=lifespan,
)

# 仅允许配置的同源地址进行修改请求；不信任浏览器之外的请求伪装成用户操作。
allowed_origins = {origin.strip().rstrip("/") for origin in auth_settings.AUTH_ALLOWED_ORIGINS.split(",") if origin.strip()}
def _valid_origin(origin: str) -> bool:
    parsed = urlsplit(origin)
    return bool(parsed.netloc and not parsed.username and not parsed.password and not parsed.path
                and not parsed.query and not parsed.fragment and parsed.scheme in {"http", "https"})

if any(not _valid_origin(origin) for origin in allowed_origins):
    raise RuntimeError("请求来源配置无效")
if not app_settings.DEBUG and (not allowed_origins or any(urlsplit(origin).scheme != "https" for origin in allowed_origins)):
    raise RuntimeError("生产环境必须配置 HTTPS 来源")

@app.middleware("http")
async def security_headers(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.method not in {"GET", "HEAD", "OPTIONS"}:
        if request.headers.get("origin") not in allowed_origins:
            return JSONResponse(status_code=403, content={"detail": "请求来源不允许"}, headers={"Cache-Control": "no-store"})
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response

@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/api/v1/auth/"):
        return JSONResponse(status_code=422, content={"detail": "用户名或密码格式不正确"})
    from fastapi.exception_handlers import request_validation_exception_handler
    return await request_validation_exception_handler(request, exc)

app.add_middleware(RequestLoggingMiddleware)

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
    DuplicateError: 409,
    NotFoundError: 404,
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
    logger.info("请求触发业务规则：%s", exc.code, extra={
        "event": "business.error", "error_code": exc.code, "status_code": status,
    })
    body = {
        "success": False,
        "error_code": exc.code,
        "message": exc.message
    }
    if isinstance(exc, DuplicateError):
        body["existing_filename"] = exc.existing_filename

    return JSONResponse(status_code=status, content=body)

# 兜底handler
@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    logger.error("请求处理失败", exc_info=exc, extra={
        "event": "http.error", "method": request.method,
        "path": getattr(request.scope.get("route"), "path", "未匹配路由"), "status_code": 500,
        "request_id": getattr(request.state, "request_log_id", None),
    })
    # Starlette 返回错误响应后仍会抛出同一异常，避免 Uvicorn 重复写入。
    exc.knowagent_logged = True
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
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True, forwarded_allow_ips=auth_settings.AUTH_TRUSTED_PROXY_IPS)

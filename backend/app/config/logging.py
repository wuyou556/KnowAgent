"""配置后端终端和文件日志。"""

import json
import logging
import time
import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import uuid4


LOG_DIR = Path(__file__).resolve().parents[2] / "logs"
request_log_id: ContextVar[str | None] = ContextVar("request_log_id", default=None)
agent_run_log: ContextVar[tuple[str, float] | None] = ContextVar("agent_run_log", default=None)
_FIELDS = ("event", "method", "path", "status_code", "state", "duration_ms", "error_code", "tool", "call_id", "ok")
http_logger = logging.getLogger("app.http")


class ConsoleFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        timestamp = self.formatTime(record, "%H:%M:%S")
        message = " ".join(record.getMessage().splitlines())
        identifier = ""
        if run := agent_run_log.get():
            identifier = f" run_id={run[0]}"
        elif request_id := getattr(record, "request_id", None) or request_log_id.get():
            identifier = f" request_id={request_id}"
        return f"{timestamp} {record.levelname:<7} {message}{identifier}"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if request_id := getattr(record, "request_id", None) or request_log_id.get():
            data["request_id"] = request_id
        if run := agent_run_log.get():
            data["run_id"] = run[0]
        data.update((key, getattr(record, key)) for key in _FIELDS if hasattr(record, key))
        if record.exc_info and record.exc_info[1] is not None:
            exc_type, _, tb = record.exc_info
            data["exception_type"] = exc_type.__name__
            if getattr(record, "hide_exception_message", False):
                # 供应商异常可能包含附件，仅保留栈帧和异常类型。
                frames = (f"  {frame.filename}:{frame.lineno} {frame.name}" for frame in traceback.extract_tb(tb))
                data["traceback"] = "\n".join([*frames, exc_type.__name__])
            else:
                data["traceback"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False)


class RequestLoggingMiddleware:
    """从 ASGI 层记录耗时，覆盖流式响应实际发送的时间。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex
        scope.setdefault("state", {})["request_log_id"] = request_id
        token = request_log_id.set(request_id)
        started = time.perf_counter()
        status = 500

        async def capture_status(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, capture_status)
        finally:
            try:
                if scope["path"] != "/health" or status >= 400:
                    route = scope.get("route")
                    path = getattr(route, "path", "未匹配路由")
                    duration = int((time.perf_counter() - started) * 1000)
                    http_logger.info("%s %s %s %dms", scope["method"], path, status, duration, extra={
                        "event": "http.request", "method": scope["method"], "path": path,
                        "status_code": status, "duration_ms": duration,
                    })
            finally:
                request_log_id.reset(token)


def _already_logged(record):
    exc = record.exc_info[1] if record.exc_info else None
    return not getattr(exc, "knowagent_logged", False)


@contextmanager
def application_logging(log_dir: Path = LOG_DIR):
    """在服务运行期间安装日志处理器，退出时释放文件句柄。"""
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    uvicorn = logging.getLogger("uvicorn")
    uvicorn_error = logging.getLogger("uvicorn.error")
    access = logging.getLogger("uvicorn.access")
    levels = {logging.getLogger(name): logging.WARNING for name in ("httpx", "httpcore", "openai")}
    levels.update({root: logging.INFO, uvicorn: logging.INFO, uvicorn_error: logging.INFO})
    previous_levels = {logger: logger.level for logger in levels}
    uvicorn_handlers, uvicorn_propagate = uvicorn.handlers[:], uvicorn.propagate
    access_disabled = access.disabled
    handlers = []
    try:
        console = logging.StreamHandler()
        handlers.append(console)
        console.setLevel(logging.INFO)
        console.setFormatter(ConsoleFormatter())
        console.addFilter(lambda record: record.levelno >= logging.WARNING or record.name == "uvicorn.error"
                          or getattr(record, "event", "").startswith(("agent.", "http.")))
        for filename, level in (("app.log", logging.INFO), ("error.log", logging.ERROR)):
            handler = RotatingFileHandler(log_dir / filename, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
            handlers.append(handler)
            handler.setLevel(level)
            handler.setFormatter(JsonFormatter())
            if level == logging.INFO:
                handler.addFilter(lambda record: record.levelno < logging.ERROR)

        for logger, level in levels.items():
            logger.setLevel(level)
        uvicorn.handlers = []
        uvicorn.propagate = True
        uvicorn_error.addFilter(_already_logged)
        access.disabled = True
        for handler in handlers:
            root.addHandler(handler)
        yield
    finally:
        for handler in handlers:
            root.removeHandler(handler)
            handler.close()
        for logger, level in previous_levels.items():
            logger.setLevel(level)
        uvicorn.handlers = uvicorn_handlers
        uvicorn.propagate = uvicorn_propagate
        uvicorn_error.removeFilter(_already_logged)
        access.disabled = access_disabled

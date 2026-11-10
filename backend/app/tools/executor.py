import asyncio
import inspect
import json
import logging
import time
from typing import Any

from pydantic import BaseModel, ValidationError

from app.tools.schemas import ToolResult
from app.tools.registry import ToolRegistry
from app.exceptions import KnowAgentError

logger = logging.getLogger(__name__)

class ToolExecutor:
    def __init__(self, registry: ToolRegistry, max_retries: int = 2, backoff_base: float = 0.5):
        self._registry = registry
        self._max_retries = max_retries
        self._backoff_base = backoff_base  # 测试传 0 跳过等待

    async def execute(self, name: str, args: dict) -> ToolResult:
        start = time.perf_counter()

        # 工具不存在
        spec = self._registry.get(name)
        if spec is None:
            available = ", ".join(self._registry.names()) or "无"
            return self._fail(start, name, f"工具 {name} 不存在。可用工具：{available}")
        
        # 参数校验
        try:
            validated = spec.args_schema.model_validate(args)
        except ValidationError as e:
            detail = "; ".join(
                f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}"
                for err in e.errors()
            )
            return self._fail(start, name, f"参数校验失败：{detail}")

        # 执行+重试
        last_error: str | None = None
        for attempt in range(self._max_retries + 1):
            try:
                # 超时后 wait_for 只是不再等待，线程池里的同步函数不会被终止，
                # 同步工具内部需自带超时（如 HTTP 请求的 timeout 参数）
                result = await asyncio.wait_for(
                    self._run_executor(spec.executor, validated),
                    timeout=spec.timeout,
                )
                content = self._to_content(result)
                duration = int((time.perf_counter() - start) * 1000)
                logger.info(
                    "tool=%s status=ok duration_ms=%d",
                    name,
                    duration,
                )
                return ToolResult(ok=True, content=content, duration_ms=duration)
            except Exception as e:
                if isinstance(e, TimeoutError):
                    last_error = f"执行超时（>{spec.timeout}s）"
                else:
                    last_error = f"{type(e).__name__}: {e}"
                retryable = self._is_retryable(e, spec.retryable)
                if not retryable or attempt >= self._max_retries:
                    break
                backoff = self._backoff_base * (2**attempt)
                logger.warning(
                    "tool=%s status=retry attempt=%d error=%s",
                    name,
                    attempt + 1,
                    last_error,
                )
                await asyncio.sleep(backoff)

        return self._fail(start, name, last_error or "未知错误")


    # 内部辅助函数
    async def _run_executor(self, executor: Any, validated: Any) -> Any:
        """支持同步和异步 executor。同步的在默认线程池中跑，避免阻塞事件循环。"""
        if inspect.iscoroutinefunction(executor):
            return await executor(validated)
        return await asyncio.to_thread(executor, validated)
    
    def _is_retryable(self, exc: Exception, spec_retryable: bool) -> bool:
        if not spec_retryable:
            return False
        if isinstance(exc, TimeoutError):
            return True
        if isinstance(exc, KnowAgentError):
            return exc.retryable
        return False
    
    def _to_content(self, result: Any) -> str:
        if isinstance(result, str):
            return result
        if isinstance(result, BaseModel):
            return result.model_dump_json()
        return json.dumps(result, ensure_ascii=False, default=str)
    
    def _fail(self, start: float, name: str, error: str) -> ToolResult:
        duration = int((time.perf_counter() - start) * 1000)
        logger.info(
            "tool=%s status=error duration_ms=%d error=%s",
            name,
            duration,
            error,
        )
        return ToolResult(ok=False, content="", duration_ms=duration, error=error)
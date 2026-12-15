"""工具参数校验、执行、重试及异常处理。"""

import asyncio
import inspect
import json
import logging
import time
from typing import Any

from pydantic import BaseModel, ValidationError

from app.exceptions import ConflictError, ImageAttachmentError, KnowAgentError, NotFoundError, PdfAttachmentError
from app.tools.registry import ToolRegistry
from app.services.chat_pdf import PdfProviderError
from app.tools.schemas import ToolImage, ToolPdf, ToolResult

logger = logging.getLogger(__name__)


class ToolExecutor:
    def __init__(self, registry: ToolRegistry, max_retries: int = 2, backoff_base: float = 0.5):
        self._registry = registry
        self._max_retries = max_retries
        self._backoff_base = backoff_base

    async def execute(self, name: str, args: dict, context=None) -> ToolResult:
        start = time.perf_counter()
        spec = self._registry.get(name)
        if spec is None:
            available = ", ".join(self._registry.names()) or "无"
            return self._fail(start, name, f"工具 {name} 不存在。可用工具：{available}")

        try:
            validated = spec.args_schema.model_validate(args)
        except ValidationError as exc:
            # 字段名只采用已声明的字段，不能将额外字段名或自定义错误原文返回模型。
            fields = spec.args_schema.model_fields
            details = []
            for error in exc.errors(include_input=False, include_context=False, include_url=False):
                loc = error["loc"] # 错误参数
                field = loc[0] if loc and isinstance(loc[0], str) and loc[0] in fields else None
                reason = "缺少必填项" if error["type"] == "missing" else "参数不符合要求"
                detail = f"{field}: {reason}" if field else reason
                if detail not in details:
                    details.append(detail)
            return self._fail(start, name, f"参数校验失败：{'; '.join(details) or '参数不符合要求'}")
        except Exception:
            logger.exception("工具参数校验发生未预期异常：工具=%s", name)
            return self._fail(start, name, "工具暂时不可用，请稍后重试。")

        for attempt in range(self._max_retries + 1):
            try:
                # 同步函数超时后仍可能在线程中运行；只有重复执行安全的工具才能开启重试。
                result = await asyncio.wait_for(
                    self._run_executor(spec.executor, validated, context, spec.requires_context), timeout=spec.timeout
                )
                image = result if isinstance(result, ToolImage) else None
                pdf = result if isinstance(result, ToolPdf) else None
                if pdf is not None:
                    content = f"已选定 PDF：{pdf.filename}"
                else:
                    content = image.text if image is not None else self._to_content(result)
                duration = int((time.perf_counter() - start) * 1000)
                logger.info("工具执行成功：工具=%s，耗时毫秒=%d", name, duration)
                return ToolResult(ok=True, content=content, duration_ms=duration, image_url=image.url if image else None, pdf=pdf)
            except asyncio.CancelledError:
                raise
            except (ImageAttachmentError, PdfAttachmentError) as exc:
                return self._fail(start, name, exc.message, error_code=exc.code)
            except Exception as exc:
                if isinstance(exc, PdfProviderError) or (name == "read_chat_pdf" and isinstance(exc, TimeoutError)):
                    logger.warning("历史 PDF 处理失败：%s", type(exc).__name__)
                    return self._fail(start, name, "PDF 暂时无法读取，请稍后重试", error_code=PdfAttachmentError.code)
                retryable = self._is_retryable(exc, spec.retryable)
                if retryable and attempt < self._max_retries:
                    logger.warning(
                        "工具执行失败，准备重试：工具=%s，次数=%d，异常类型=%s",
                        name, attempt + 1, type(exc).__name__,
                    )
                    await asyncio.sleep(self._backoff_base * (2 ** attempt))
                    continue
                if isinstance(exc, TimeoutError):
                    error = "工具执行超时，请稍后重试。"
                elif isinstance(exc, KnowAgentError):
                    logger.warning(
                        "工具业务异常：工具=%s，异常类型=%s，错误码=%s",
                        name, type(exc).__name__, exc.code,
                    )
                    error = self._business_error_message(exc)
                else:
                    logger.exception("工具执行发生未预期异常：工具=%s，异常类型=%s", name, type(exc).__name__)
                    error = "工具暂时不可用，请稍后重试。"
                return self._fail(start, name, error)

        return self._fail(start, name, "工具暂时不可用，请稍后重试。")

    @staticmethod
    def _business_error_message(exc: KnowAgentError) -> str:
        # 仅使用固定文案，不将业务异常中可能包含的用户输入或内部信息返回模型。
        if isinstance(exc, NotFoundError):
            return "请求的资源不存在。"
        if isinstance(exc, ConflictError):
            return "请求与当前资源状态冲突。"
        return "工具业务处理失败，请稍后重试。"

    async def _run_executor(self, executor: Any, validated: Any, context: Any, requires_context: bool) -> Any:
        """同步工具在线程池中执行，避免阻塞事件循环。"""
        if requires_context and context is None:
            raise ValueError("缺少可信的用户上下文")
        args = (validated, context) if requires_context else (validated,)
        if inspect.iscoroutinefunction(executor):
            return await executor(*args)
        return await asyncio.to_thread(executor, *args)

    def _is_retryable(self, exc: Exception, spec_retryable: bool) -> bool:
        if not spec_retryable:
            return False
        if isinstance(exc, TimeoutError):
            return True
        return False

    def _to_content(self, result: Any) -> str:
        if isinstance(result, str):
            return result
        if isinstance(result, BaseModel):
            return result.model_dump_json()
        return json.dumps(result, ensure_ascii=False, default=str)

    def _fail(self, start: float, name: str, error: str, *, error_code: str | None = None) -> ToolResult:
        duration = int((time.perf_counter() - start) * 1000)
        logger.info("工具执行失败：工具=%s，耗时毫秒=%d", name, duration)
        return ToolResult(ok=False, content="", duration_ms=duration, error=error, error_code=error_code)

# backend/app/tools/schemas.py
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from pydantic import BaseModel

class ToolPermission(str, Enum):
    """工具权限级别。"""

    READ = "read"
    TASK = "task"
    WRITE = "write"
    DELETE = "delete"


@dataclass
class ToolSpec:
    """一个工具的完整描述。

    executor 签名：(args: BaseModel) -> str | dict | BaseModel，同步或 async 均可。
    同步函数由 Executor 放进线程池执行；Graph Tool 的 executor 也走同一签名。
    """

    name: str
    description: str
    args_schema: type[BaseModel]
    executor: Callable[[BaseModel], Any]
    permission: ToolPermission = ToolPermission.READ
    display_name: str = ""
    timeout: float = 30.0
    retryable: bool = False
    requires_context: bool = False


@dataclass(frozen=True)
class ToolImage:
    """用于本轮模型输入的图片及可持久化的文字说明。"""

    text: str
    url: str = field(repr=False)


@dataclass(frozen=True)
class ToolPdf:
    """用于本轮模型请求的 PDF 标识。"""

    filename: str
    file_id: str = field(repr=False)


@dataclass
class ToolResult:
    """工具执行结果。ok=False 时 error 必填，content 可为空串。"""

    ok: bool
    content: str
    duration_ms: int
    error: str | None = None
    error_code: str | None = None
    image_url: str | None = field(default=None, repr=False)
    pdf: ToolPdf | None = field(default=None, repr=False)
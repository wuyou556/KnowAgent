from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field


class MarkdownUploadResponse(BaseModel):
    """Markdown 上传成功响应"""
    success: bool = True
    message: str
    source_id: UUID
    filename: str
    size: int  # 文件大小（字节）
    content_hash: str
    parse_status: str
    created_at: datetime

class ErrorResponse(BaseModel):
    """错误响应"""
    success: bool = False
    error_code: str
    message: str
    detail: Optional[str] = None
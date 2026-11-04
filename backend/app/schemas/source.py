from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

class SourceStatusResponse(BaseModel):
    """前端轮询响应"""
    source_id: UUID
    parse_status: str = Field(..., description=" pending / parsing / awaiting_confirm / confirmed / rejected / failed ")
    retry_count: int
    parse_error: str|None

class SourceDetailResponse(BaseModel):
    """结果查询"""
    source_id: UUID
    parse_status: str = Field(..., description=" pending / parsing / awaiting_confirm / confirmed / rejected / failed ")
    retry_count: int
    parse_error: str|None
    parsed_result: dict|None


class SourceListItem(BaseModel):
    """上传记录列表项，不含 parsed_result 等大字段"""
    source_id: UUID
    filename: str
    status: str = Field(..., description=" pending / parsing / awaiting_confirm / confirmed / rejected / failed ")
    created_at: datetime


class SourceListResponse(BaseModel):
    """上传记录分页"""
    items: list[SourceListItem]
    total: int
    page: int
    page_size: int


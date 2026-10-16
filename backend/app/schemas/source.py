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



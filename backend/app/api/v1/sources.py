from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.schemas.source import SourceDetailResponse,SourceStatusResponse
from app.database import get_db
from app.models.knowledge import KnowledgeSource

router = APIRouter(prefix="/sources", tags=["sources"])

@router.get(
    "/{source_id}",
    response_model=SourceStatusResponse,
    summary="前端轮询文件解析状态"
)
def get_source_status(source_id: UUID, db:Session = Depends(get_db)):
    source = db.get(KnowledgeSource, source_id)
    return SourceStatusResponse(
        source_id=source.id,
        parse_status=source.parse_status,
        retry_count=source.retry_count,
        parse_error=source.parse_error
    )

@router.get(
    "/{source_id}/result",
    response_model=SourceDetailResponse,
    summary="前端查询文件解析结果"
)
def get_sources_result(source_id: UUID, db:Session = Depends(get_db)):
    source = db.get(KnowledgeSource, source_id)
    return SourceDetailResponse(
        source_id=source.id,
        parse_status=source.parse_status,
        retry_count=source.retry_count,
        parse_error=source.parse_error,
        parsed_result=source.parsed_result
    )
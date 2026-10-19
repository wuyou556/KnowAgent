from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.schemas.source import SourceDetailResponse, SourceStatusResponse
from app.schemas.upload import ErrorResponse
from app.database import get_db
from app.exceptions import NotFoundError
from app.models.knowledge import KnowledgeSource

router = APIRouter(prefix="/sources", tags=["sources"])


def _get_source_or_404(db: Session, source_id: UUID) -> KnowledgeSource:
    """按主键取 source，不存在就抛 NotFoundError。"""
    source = db.get(KnowledgeSource, source_id)
    if source is None:
        raise NotFoundError(f"source 不存在: {source_id}")
    return source

@router.get(
    "/{source_id}",
    response_model=SourceStatusResponse,
    summary="前端轮询文件解析状态",
    responses={404: {"model": ErrorResponse, "description": "source 不存在"}},
)
def get_source_status(source_id: UUID, db: Session = Depends(get_db)):
    source = _get_source_or_404(db, source_id)
    return SourceStatusResponse(
        source_id=source.id,
        parse_status=source.parse_status,
        retry_count=source.retry_count,
        parse_error=source.parse_error
    )

@router.get(
    "/{source_id}/result",
    response_model=SourceDetailResponse,
    summary="前端查询文件解析结果",
    responses={404: {"model": ErrorResponse, "description": "source 不存在"}},
)
def get_sources_result(source_id: UUID, db: Session = Depends(get_db)):
    source = _get_source_or_404(db, source_id)
    return SourceDetailResponse(
        source_id=source.id,
        parse_status=source.parse_status,
        retry_count=source.retry_count,
        parse_error=source.parse_error,
        parsed_result=source.parsed_result
    )
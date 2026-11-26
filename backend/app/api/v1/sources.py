from app.api.v1.auth import get_current_user
from app.models.auth import User
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.schemas.source import SourceDetailResponse, SourceListResponse, SourceStatusResponse
from app.schemas.knowledge_parse import LLM_ParsedKnowledge
from app.schemas.upload import ErrorResponse
from app.services.knowledge_service import KnowledgeService
from app.database import get_db
from app.exceptions import NotFoundError
from app.models.knowledge import KnowledgeSource

router = APIRouter(prefix="/sources", tags=["sources"])


def _get_source_or_404(db: Session, source_id: UUID, user_id: UUID) -> KnowledgeSource:
    """按主键取 source，不存在就抛 NotFoundError。"""
    source = db.execute(select(KnowledgeSource).where(KnowledgeSource.id == source_id, KnowledgeSource.user_id == user_id)).scalar_one_or_none()
    if source is None:
        raise NotFoundError(f"source 不存在: {source_id}")
    return source

MAX_PAGE_SIZE = 100

@router.get("", response_model=SourceListResponse, summary="上传记录分页（全部状态，最新在前）")
def list_sources(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return KnowledgeService(db, user.id).list_sources(page, page_size)

@router.get(
    "/{source_id}",
    response_model=SourceStatusResponse,
    summary="前端轮询文件解析状态",
    responses={404: {"model": ErrorResponse, "description": "source 不存在"}},
)
def get_source_status(source_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    source = _get_source_or_404(db, source_id, user.id)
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
def get_sources_result(source_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    source = _get_source_or_404(db, source_id, user.id)
    return SourceDetailResponse(
        source_id=source.id,
        parse_status=source.parse_status,
        retry_count=source.retry_count,
        parse_error=source.parse_error,
        parsed_result=source.parsed_result
    )

@router.post("/{source_id}/confirm", response_model=SourceStatusResponse)
def confirm_source(source_id: UUID, payload: LLM_ParsedKnowledge, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    service = KnowledgeService(db, user.id)
    source = service.confirm_source(source_id, payload)
    return SourceStatusResponse(
        source_id=source.id,
        parse_status=source.parse_status,
        retry_count=source.retry_count,
        parse_error=source.parse_error
    )

@router.post("/{source_id}/reject", response_model=SourceStatusResponse)
def reject_source(source_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    service = KnowledgeService(db, user.id)
    source = service.reject_source(source_id)
    return SourceStatusResponse(
        source_id=source.id,
        parse_status=source.parse_status,
        retry_count=source.retry_count,
        parse_error=source.parse_error
    )
from app.api.v1.auth import get_current_user
from app.models.auth import User
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.knowledge_point import KnowledgePointDetailResult, KnowledgeTreeResponse
from app.services.knowledge_service import KnowledgeService

router = APIRouter(prefix="/knowledge-points", tags=["knowledge-points"])


@router.get("", response_model=KnowledgeTreeResponse, summary="按 Category 展示知识树")
def get_knowledge_tree(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return KnowledgeService(db, user.id).get_category_tree()


@router.get(
    "/{knowledge_point_id}",
    response_model=KnowledgePointDetailResult,
    summary="读取知识点完整 Markdown 和来源",
)
def get_knowledge_point_detail(knowledge_point_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return KnowledgeService(db, user.id).get_knowledge_point_detail(knowledge_point_id)

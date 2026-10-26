from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.knowledge_point import SourceTreeResponse
from app.services.knowledge_service import KnowledgeService

router = APIRouter(prefix="/knowledge-points", tags=["knowledge-points"])


@router.get("", response_model=SourceTreeResponse, summary="知识库树形展示")
def get_knowledge_tree(db: Session = Depends(get_db)):
    return KnowledgeService(db).get_source_tree()

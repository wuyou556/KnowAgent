from typing import Optional
from uuid import UUID
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgePoint


def create_knowledge_point(
    db: Session,
    source_id: UUID,
    title: str,
    full_title: str,
    level: int,
    parent_id: Optional[UUID] = None,
    content: Optional[str] = None,
    embedding: Optional[list[float]] = None
) -> KnowledgePoint:
    now = datetime.now(timezone.utc)
    kp = KnowledgePoint(
        source_id=source_id,
        title=title,
        full_title=full_title,
        level=level,
        parent_id=parent_id,
        content=content,
        embedding=embedding,
        created_at=now,
        updated_at=now
    )
    db.add(kp)
    db.flush()
    return kp


def get_knowledge_point_by_id(
    db: Session,
    kp_id: UUID
) -> Optional[KnowledgePoint]:
    """根据 ID 查询知识点"""
    stmt = select(KnowledgePoint).where(KnowledgePoint.id == kp_id)
    return db.execute(stmt).scalar_one_or_none()

def get_knowledge_point_list(db: Session) -> list[KnowledgePoint]:
    stmt = select(KnowledgePoint).order_by(KnowledgePoint.created_at)
    points = db.execute(stmt).scalars().all()
    return points
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.knowledge import KnowledgeSource

def get_source_list(db: Session) -> list[KnowledgeSource]:
    stmt = select(KnowledgeSource).order_by(KnowledgeSource.created_at)
    sources = db.execute(stmt).scalars().all()
    return sources
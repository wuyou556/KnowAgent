from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge import Category, KnowledgeChunk, KnowledgePoint


def query_similar_knowledge_chunks(
    db: Session,
    query_vector: list[float],
    user_id: UUID,
    category: UUID | None = None,
    top_k: int = 5,
):
    distance = KnowledgeChunk.embedding.cosine_distance(query_vector)
    conditions = [
        KnowledgePoint.user_id == user_id,
        KnowledgeChunk.embedding_status == "completed",
        KnowledgeChunk.embedding.is_not(None),
    ]
    if category is not None:
        conditions.append(Category.id == category)

    statement = (
        select(KnowledgeChunk, KnowledgePoint, Category, distance.label("distance"))
        .join(KnowledgePoint, KnowledgePoint.id == KnowledgeChunk.knowledge_point_id)
        .join(Category, Category.id == KnowledgePoint.category_id)
        .where(*conditions)
        .order_by(distance.asc(), KnowledgeChunk.id.asc())
        .limit(top_k)
    )
    return db.execute(statement).all()

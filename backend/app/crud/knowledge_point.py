from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge import Category, KnowledgePoint


def create_knowledge_point(
    db: Session,
    user_id: UUID,
    category_id: UUID | None,
    title: str,
    full_title: str,
    content: str | None = None,
    content_titles: list[dict] | None = None,
    object_key: str | None = None,
    id: UUID | None = None,
) -> KnowledgePoint:
    now = datetime.now(timezone.utc)
    kp = KnowledgePoint(
        id=id or uuid4(),
        user_id=user_id,
        category_id=category_id,
        title=title,
        full_title=full_title,
        content=content,
        content_titles=content_titles,
        object_key=object_key,
        created_at=now,
        updated_at=now,
    )
    db.add(kp)
    db.flush()
    return kp


def list_recent_knowledge_points(db: Session, user_id: UUID, *, limit: int, days: int | None = None):
    """按创建时间倒序列出当前用户最近创建的知识点。"""
    stmt = (
        select(KnowledgePoint.id, KnowledgePoint.title, KnowledgePoint.full_title,
               Category.id.label("category_id"), Category.title.label("category_title"),
               KnowledgePoint.created_at, KnowledgePoint.updated_at)
        .join(Category, Category.id == KnowledgePoint.category_id)
        .where(KnowledgePoint.user_id == user_id, Category.user_id == user_id)
        .order_by(KnowledgePoint.created_at.desc(), KnowledgePoint.id.desc())
        .limit(limit)
    )
    if days is not None:
        stmt = stmt.where(KnowledgePoint.created_at >= datetime.now(timezone.utc) - timedelta(days=days))
    return db.execute(stmt).all()


def get_knowledge_point_by_id(db: Session, kp_id: UUID, user_id: UUID) -> Optional[KnowledgePoint]:
    return db.execute(
        select(KnowledgePoint).where(KnowledgePoint.id == kp_id, KnowledgePoint.user_id == user_id)
    ).scalar_one_or_none()


def get_knowledge_point_list(db: Session, user_id: UUID) -> list[KnowledgePoint]:
    stmt = select(KnowledgePoint).where(KnowledgePoint.user_id == user_id).order_by(KnowledgePoint.created_at, KnowledgePoint.id)
    return list(db.execute(stmt).scalars().all())


def search_knowledge_points(db: Session, keyword: str, limit: int, user_id: UUID):
    """按标题字面匹配知识点，不包含分类。"""
    stmt = (
        select(KnowledgePoint.id, KnowledgePoint.title, KnowledgePoint.full_title)
        .where(
            KnowledgePoint.title.icontains(keyword, autoescape=True),
            KnowledgePoint.user_id == user_id,
        )
        .order_by(KnowledgePoint.full_title, KnowledgePoint.id)
        .limit(limit)
    )
    return db.execute(stmt).all()


def get_knowledge_point_content(db: Session, kp_id: UUID, user_id: UUID):
    stmt = select(
        KnowledgePoint.id,
        KnowledgePoint.title,
        KnowledgePoint.full_title,
        KnowledgePoint.content,
        KnowledgePoint.object_key,
    ).where(KnowledgePoint.id == kp_id, KnowledgePoint.user_id == user_id)
    return db.execute(stmt).one_or_none()


def get_knowledge_point_detail(db: Session, kp_id: UUID, user_id: UUID):
    point = get_knowledge_point_by_id(db, kp_id, user_id)
    if point is None:
        return None
    category = None
    if point.category_id is not None:
        category = db.get(Category, point.category_id)
    return point, category

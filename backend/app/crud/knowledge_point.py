from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgePoint


def create_knowledge_point(
    db: Session,
    source_id: UUID | None,
    category_id: UUID | None,
    node_type: str,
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
        source_id=source_id,
        category_id=category_id,
        node_type=node_type,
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


def get_knowledge_point_by_id(db: Session, kp_id: UUID) -> Optional[KnowledgePoint]:
    return db.execute(
        select(KnowledgePoint).where(KnowledgePoint.id == kp_id)
    ).scalar_one_or_none()


def get_knowledge_point_list(db: Session) -> list[KnowledgePoint]:
    stmt = select(KnowledgePoint).order_by(KnowledgePoint.created_at, KnowledgePoint.id)
    return list(db.execute(stmt).scalars().all())


def search_knowledge_points(db: Session, keyword: str, limit: int):
    """按标题字面匹配知识点，不包含分类。"""
    stmt = (
        select(KnowledgePoint.id, KnowledgePoint.title, KnowledgePoint.full_title)
        .where(
            KnowledgePoint.node_type == "knowledge_point",
            KnowledgePoint.title.icontains(keyword, autoescape=True),
        )
        .order_by(KnowledgePoint.full_title, KnowledgePoint.id)
        .limit(limit)
    )
    return db.execute(stmt).all()


def get_knowledge_point_content(db: Session, kp_id: UUID):
    stmt = select(
        KnowledgePoint.id,
        KnowledgePoint.title,
        KnowledgePoint.full_title,
        KnowledgePoint.node_type,
        KnowledgePoint.content,
        KnowledgePoint.object_key,
    ).where(KnowledgePoint.id == kp_id)
    return db.execute(stmt).one_or_none()


def get_knowledge_point_detail(db: Session, kp_id: UUID):
    point = db.get(KnowledgePoint, kp_id)
    if point is None:
        return None
    category = None
    if point.node_type == "knowledge_point" and point.category_id is not None:
        category = db.get(KnowledgePoint, point.category_id)
    source = None
    if point.source_id is not None:
        from app.models.knowledge import KnowledgeSource

        source = db.get(KnowledgeSource, point.source_id)
    return point, category, source


def get_knowledge_point_relations(db: Session, kp_id: UUID):
    """读取 Category / KnowledgePoint 的直接父子和同级关系。"""
    columns = (
        KnowledgePoint.id,
        KnowledgePoint.source_id,
        KnowledgePoint.title,
        KnowledgePoint.full_title,
        KnowledgePoint.node_type,
        KnowledgePoint.category_id,
    )
    target = db.execute(
        select(*columns).where(KnowledgePoint.id == kp_id)
    ).one_or_none()
    if target is None:
        return None

    parent = None
    if target.category_id is not None:
        parent = db.execute(
            select(*columns).where(KnowledgePoint.id == target.category_id)
        ).one_or_none()

    children = db.execute(
        select(*columns)
        .where(KnowledgePoint.category_id == target.id)
        .order_by(KnowledgePoint.full_title, KnowledgePoint.id)
    ).all()

    if target.node_type == "category":
        sibling_filter = KnowledgePoint.node_type == "category"
        sibling_category_filter = KnowledgePoint.category_id.is_(None)
    else:
        sibling_filter = KnowledgePoint.node_type == "knowledge_point"
        sibling_category_filter = KnowledgePoint.category_id == target.category_id

    siblings = db.execute(
        select(*columns)
        .where(
            sibling_filter,
            sibling_category_filter,
            KnowledgePoint.id != target.id,
        )
        .order_by(KnowledgePoint.full_title, KnowledgePoint.id)
    ).all()

    return target, parent, children, siblings

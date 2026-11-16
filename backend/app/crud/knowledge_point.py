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

def search_knowledge_points(db: Session, keyword: str, limit: int):
    """按标题进行字面包含匹配，仅读取搜索结果需要的字段。"""
    stmt = (
        select(KnowledgePoint.id, KnowledgePoint.title, KnowledgePoint.full_title)
        .where(KnowledgePoint.title.icontains(keyword, autoescape=True))
        .order_by(KnowledgePoint.full_title, KnowledgePoint.id)
        .limit(limit)
    )
    return db.execute(stmt).all()


def get_knowledge_point_content(db: Session, kp_id: UUID):
    """按 ID 读取知识点讲解所需字段，不加载 embedding 等无关字段。"""
    stmt = select(
        KnowledgePoint.id,
        KnowledgePoint.title,
        KnowledgePoint.full_title,
        KnowledgePoint.level,
        KnowledgePoint.content,
    ).where(KnowledgePoint.id == kp_id)
    return db.execute(stmt).one_or_none()


def get_knowledge_point_relations(db: Session, kp_id: UUID):
    """读取目标知识点及其父级、子级和兄弟节点的标题信息。"""
    summary_columns = (
        KnowledgePoint.id,
        KnowledgePoint.source_id,
        KnowledgePoint.title,
        KnowledgePoint.full_title,
        KnowledgePoint.level,
        KnowledgePoint.parent_id,
    )
    target = db.execute(
        select(*summary_columns).where(KnowledgePoint.id == kp_id)
    ).one_or_none()
    if target is None:
        return None

    parent = None
    if target.parent_id is not None:
        parent = db.execute(
            select(*summary_columns).where(
                KnowledgePoint.id == target.parent_id,
                KnowledgePoint.source_id == target.source_id,
            )
        ).one_or_none()

    children = db.execute(
        select(*summary_columns)
        .where(
            KnowledgePoint.parent_id == target.id,
            KnowledgePoint.source_id == target.source_id,
        )
        .order_by(KnowledgePoint.full_title, KnowledgePoint.id)
    ).all()

    sibling_parent_filter = (
        KnowledgePoint.parent_id == target.parent_id
        if target.parent_id is not None
        else KnowledgePoint.parent_id.is_(None)
    )
    siblings = db.execute(
        select(*summary_columns)
        .where(
            sibling_parent_filter,
            KnowledgePoint.source_id == target.source_id,
            KnowledgePoint.id != target.id,
        )
        .order_by(KnowledgePoint.full_title, KnowledgePoint.id)
    ).all()

    return target, parent, children, siblings

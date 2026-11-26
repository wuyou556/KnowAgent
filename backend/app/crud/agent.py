from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.agent import AgentMessage, AgentSession


def create_agent_session(db: Session, title: str | None, user_id: UUID) -> AgentSession:
    session = AgentSession(title=title, user_id=user_id)
    db.add(session)
    db.flush()
    return session


def get_agent_session(db: Session, session_id: UUID, user_id: UUID) -> AgentSession | None:
    return db.execute(select(AgentSession).where(AgentSession.id == session_id, AgentSession.user_id == user_id)).scalar_one_or_none()


def list_agent_sessions_page(db: Session, page: int, page_size: int, user_id: UUID) -> tuple[list, int]:
    total = db.execute(select(func.count()).select_from(AgentSession).where(AgentSession.user_id == user_id)).scalar_one()
    latest_content = (
        select(AgentMessage.content)
        .where(AgentMessage.session_id == AgentSession.id)
        .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    latest_created_at = (
        select(AgentMessage.created_at)
        .where(AgentMessage.session_id == AgentSession.id)
        .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    stmt = (
        select(
            AgentSession.id,
            AgentSession.title,
            AgentSession.created_at,
            AgentSession.updated_at,
            latest_content.label("last_message_content"),
            latest_created_at.label("last_message_at"),
        )
        .where(AgentSession.user_id == user_id)
        .order_by(AgentSession.updated_at.desc(), AgentSession.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(db.execute(stmt).all()), total


class InvalidHistoryCursor(ValueError):
    """The cursor does not belong to the requested session."""


def list_agent_messages(db: Session, session_id: UUID, limit: int, before_id: UUID | None) -> dict:
    # 过滤条件
    conditions = [
        AgentMessage.session_id == session_id
    ]
    # 定位游标消息
    if before_id is not None:
        cursor = db.execute(
            select(
                AgentMessage.created_at,
                AgentMessage.id
            )
            .where(
                AgentMessage.id == before_id,
                AgentMessage.session_id == session_id
            )
        ).first()

        if cursor is None:
            raise InvalidHistoryCursor("游标消息不存在或不属于当前会话")

        conditions.append(
            or_(
                AgentMessage.created_at < cursor.created_at,
                and_(
                    AgentMessage.created_at == cursor.created_at,
                    AgentMessage.id < cursor.id
                )
            )
        )

    stmt = (
        select(AgentMessage)
        .where(*conditions)
        .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
        .limit(limit+1)
    )
    messages = list(db.execute(stmt).scalars().all())

    has_more = len(messages) > limit
    messages = messages[:limit]
    messages.reverse()
    return {
        "items": messages,
        "has_more": has_more,
        "next_cursor": messages[0].id if has_more and messages else None,
    }


def get_turn_messages(db: Session, session_id: UUID, turn_id: UUID) -> list[AgentMessage]:
    stmt = (
        select(AgentMessage)
        .where(
            AgentMessage.session_id == session_id,
            AgentMessage.turn_id == turn_id,
        )
        .order_by(AgentMessage.created_at.asc(), AgentMessage.id.asc())
    )
    return list(db.execute(stmt).scalars().all())


def create_agent_message(
    db: Session,
    *,
    session_id: UUID,
    turn_id: UUID,
    role: str,
    content: str,
) -> AgentMessage:
    message = AgentMessage(
        session_id=session_id,
        turn_id=turn_id,
        role=role,
        content=content,
    )
    db.add(message)
    db.flush()
    return message


def touch_agent_session(db: Session, session: AgentSession) -> None:
    session.updated_at = datetime.now(timezone.utc)
    db.flush()

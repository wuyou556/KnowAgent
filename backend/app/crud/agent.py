from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.agent import AgentMessage, AgentSession


def create_agent_session(db: Session, title: str | None) -> AgentSession:
    session = AgentSession(title=title)
    db.add(session)
    db.flush()
    return session


def get_agent_session(db: Session, session_id: UUID) -> AgentSession | None:
    return db.get(AgentSession, session_id)


def list_agent_sessions_page(db: Session, page: int, page_size: int) -> tuple[list, int]:
    total = db.execute(select(func.count()).select_from(AgentSession)).scalar_one()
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
        .order_by(AgentSession.updated_at.desc(), AgentSession.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(db.execute(stmt).all()), total


def list_agent_messages(db: Session, session_id: UUID) -> list[AgentMessage]:
    stmt = (
        select(AgentMessage)
        .where(AgentMessage.session_id == session_id)
        .order_by(AgentMessage.created_at.asc(), AgentMessage.id.asc())
    )
    return list(db.execute(stmt).scalars().all())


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

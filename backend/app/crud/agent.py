import hashlib
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.agent import AgentMessage, AgentSession


# 会话

def create_agent_session(db: Session, title: str | None, user_id: UUID) -> AgentSession:
    session = AgentSession(title=title, user_id=user_id)
    db.add(session)
    db.flush()
    return session


def get_agent_session(
    db: Session, session_id: UUID, user_id: UUID, *, include_deleting: bool = False,
) -> AgentSession | None:
    stmt = select(AgentSession).where(AgentSession.id == session_id, AgentSession.user_id == user_id)
    if not include_deleting:
        stmt = stmt.where(AgentSession.deleting.is_(False))
    return db.execute(stmt).scalar_one_or_none()


def acquire_agent_session_lock(db: Session, session_id: UUID, *, shared: bool) -> bool:
    """防止会话删除与附件写入、主图或导入恢复并发。"""
    # 仅pgsql下有并发保护
    if db.get_bind().dialect.name != "postgresql":
        return True
    # 将 128 bit 的 session_id 通过 BLAKE2b 哈希映射为 64 bit 整数作为 Advisory Lock 的 key。
    # 不同 session_id 理论上可能发生哈希碰撞，导致不同会话竞争同一把锁。
    digest = hashlib.blake2b(session_id.bytes, digest_size=8, person=b"agent-session").digest()
    key = int.from_bytes(digest, "big", signed=True)
    lock = func.pg_try_advisory_xact_lock_shared if shared else func.pg_try_advisory_xact_lock
    return bool(db.scalar(select(lock(key))))


def acquire_agent_stream_lock(db: Session, session_id: UUID) -> bool:
    """同一会话内只运行一个主图轮次，避免重试和检查点写入交错。"""
    if db.get_bind().dialect.name != "postgresql":
        return True
    digest = hashlib.blake2b(session_id.bytes, digest_size=8, person=b"agent-stream").digest()
    key = int.from_bytes(digest, "big", signed=True)
    return bool(db.scalar(select(func.pg_try_advisory_xact_lock(key))))


def iter_agent_attachments(db: Session, user_id: UUID, session_id: UUID):
    """按时间倒序查询用户在指定会话中的附件消息。"""
    stmt = (
        select(AgentMessage.id, AgentMessage.created_at, AgentMessage.attachments, AgentMessage.content)
        .join(AgentSession, AgentSession.id == AgentMessage.session_id)
        .where(
            AgentMessage.session_id == session_id,
            AgentMessage.role == "user",
            AgentSession.user_id == user_id,
            AgentSession.deleting.is_(False),
            AgentMessage.attachments != [],
        )
        .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
        .execution_options(yield_per=50)
    )
    yield from db.execute(stmt)


def list_agent_sessions_page(db: Session, page: int, page_size: int, user_id: UUID) -> tuple[list, int]:
    total = db.execute(
        select(func.count())
        .select_from(AgentSession)
        .where(AgentSession.user_id == user_id)
    ).scalar_one()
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
    """游标消息不属于请求的会话。"""


# 消息

def list_agent_messages(db: Session, session_id: UUID, limit: int, before_id: UUID | None) -> dict:
    conditions = [AgentMessage.session_id == session_id]
    if before_id is not None:
        cursor = db.execute(
            select(AgentMessage.created_at, AgentMessage.id).where(
                AgentMessage.id == before_id,
                AgentMessage.session_id == session_id,
            )
        ).first()
        if cursor is None:
            raise InvalidHistoryCursor("游标消息不存在或不属于当前会话")
        conditions.append(
            or_(
                AgentMessage.created_at < cursor.created_at,
                and_(
                    AgentMessage.created_at == cursor.created_at,
                    AgentMessage.id < cursor.id,
                ),
            )
        )

    messages = list(
        db.execute(
            select(AgentMessage)
            .where(*conditions)
            .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
            .limit(limit + 1)
        ).scalars().all()
    )
    has_more = len(messages) > limit
    messages = messages[:limit]
    messages.reverse()
    return {
        "items": messages,
        "has_more": has_more,
        "next_cursor": messages[0].id if has_more and messages else None,
    }


def get_turn_messages(db: Session, session_id: UUID, turn_id: UUID) -> list[AgentMessage]:
    return list(
        db.execute(
            select(AgentMessage)
            .where(
                AgentMessage.session_id == session_id,
                AgentMessage.turn_id == turn_id,
            )
            .order_by(AgentMessage.created_at.asc(), AgentMessage.id.asc())
        ).scalars().all()
    )


def create_agent_message(
    db: Session,
    *,
    session_id: UUID,
    turn_id: UUID,
    role: str,
    content: str,
    attachments: list[dict] | None = None,
    content_parts: list[dict] | None = None,
) -> AgentMessage:
    message = AgentMessage(
        session_id=session_id,
        turn_id=turn_id,
        role=role,
        content=content,
        content_parts=content_parts,
        attachments=attachments or [],
    )
    db.add(message)
    db.flush()
    return message


def get_agent_message(db: Session, session_id: UUID, message_id: UUID) -> AgentMessage | None:
    return db.execute(
        select(AgentMessage).where(
            AgentMessage.session_id == session_id,
            AgentMessage.id == message_id,
        )
    ).scalar_one_or_none()


def touch_agent_session(db: Session, session: AgentSession) -> None:
    session.updated_at = datetime.now(timezone.utc)
    db.flush()

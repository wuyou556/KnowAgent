"""只从会话消息的可见文字构建总结批次。"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.orm import Session, aliased

from app.crud.agent import get_agent_session
from app.exceptions import NotFoundError
from app.models.agent import AgentMessage, AgentSession, ConversationSummaryProposal

MAX_SUMMARY_TURNS = 40
MAX_SUMMARY_CHARS = 48_000


@dataclass
class SummaryBatch:
    messages: list[dict[str, str]]
    # 本次批次最后一个完整对话轮次的 assistant 消息 ID
    cursor_id: UUID | None = None
    has_more: bool = False


def load_summary_batch(db: Session, user_id: UUID, session_id: UUID, request_id: UUID) -> SummaryBatch:
    session = get_agent_session(db, session_id, user_id)
    request = db.get(AgentMessage, request_id)
    if session is None or request is None or request.session_id != session_id or request.role != "user":
        raise NotFoundError("总结请求不存在")
    question = aliased(AgentMessage)
    completed_order = tuple_(AgentMessage.created_at, AgentMessage.id)
    stmt = (
        select(AgentMessage.id, AgentMessage.content, question.id, question.content)
        .join(question, (question.session_id == AgentMessage.session_id) & (question.turn_id == AgentMessage.turn_id))
        .where(
            AgentMessage.session_id == session_id, AgentMessage.role == "assistant", question.role == "user",
            question.is_summary_turn.is_(False), AgentMessage.is_summary_turn.is_(False),
            completed_order < (request.created_at, request.id),
            or_(func.trim(AgentMessage.content) != "", func.trim(question.content) != ""),
        )
        .order_by(AgentMessage.created_at, AgentMessage.id)
        .limit(MAX_SUMMARY_TURNS + 1)
    )
    if session.summary_cursor_id is not None:
        cursor = db.get(AgentMessage, session.summary_cursor_id)
        if cursor is None or cursor.session_id != session_id:
            raise RuntimeError("会话总结游标无效")
        stmt = stmt.where(completed_order > (cursor.created_at, cursor.id))

    batch = SummaryBatch([])
    total_chars = 0
    for index, (answer_id, answer, question_id, text) in enumerate(db.execute(stmt)):
        turn = [
            {"message_id": str(message_id), "role": role, "content": content}
            for message_id, role, content in ((question_id, "user", text), (answer_id, "assistant", answer))
            if content.strip()
        ]
        size = sum(len(item["content"]) for item in turn)
        if index >= MAX_SUMMARY_TURNS or total_chars + size > MAX_SUMMARY_CHARS:
            batch.has_more = True
            break
        if turn:
            batch.messages.extend(turn)
            batch.cursor_id = answer_id
            total_chars += size
    return batch


def get_summary_proposal(db: Session, user_id: UUID, session_id: UUID, proposal_id: UUID, *, lock=False):
    stmt = select(ConversationSummaryProposal).join(AgentSession).where(
        ConversationSummaryProposal.id == proposal_id,
        ConversationSummaryProposal.session_id == session_id,
        AgentSession.user_id == user_id,
        AgentSession.deleting.is_(False),
    )
    if lock:
        stmt = stmt.with_for_update(of=ConversationSummaryProposal)
    return db.scalar(stmt)


def read_proposal_messages(db: Session, proposal: ConversationSummaryProposal) -> list[dict[str, str]]:
    ids = [UUID(value) for value in proposal.message_ids]
    rows = db.execute(select(AgentMessage.id, AgentMessage.role, AgentMessage.content).where(
        AgentMessage.session_id == proposal.session_id,
        AgentMessage.id.in_(ids),
        AgentMessage.is_summary_turn.is_(False),
    )).all()
    by_id = {row.id: row for row in rows}
    if not ids or any(message_id not in by_id for message_id in ids):
        return []
    return [
        {"message_id": str(message_id), "role": by_id[message_id].role, "content": by_id[message_id].content}
        for message_id in ids
    ]

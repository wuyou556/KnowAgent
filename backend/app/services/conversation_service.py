import logging
from dataclasses import dataclass
from typing import AsyncIterator
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent.service import stream_agent
from app.crud.agent import (
    create_agent_message,
    create_agent_session,
    get_agent_session,
    get_turn_messages,
    list_agent_messages,
    list_agent_sessions_page,
    touch_agent_session,
)
from app.exceptions import ConflictError, NotFoundError
from app.models.agent import AgentMessage, AgentSession
from app.schemas.chat import (
    AgentSessionListItem,
    AgentSessionListResponse,
    HistoryMessage,
    HistoryResponse,
    SessionResponse,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreparedTurn:
    session_id: UUID
    turn_id: UUID
    message: str
    replay_response: str | None = None


class ConversationService:
    """Agent 会话消息的唯一协调者。"""

    def __init__(self, db: Session, user_id: UUID):
        self.db = db
        self.user_id = user_id

    def create_session(self, title: str | None) -> SessionResponse:
        try:
            session = create_agent_session(self.db, title, self.user_id)
            self.db.commit()
            self.db.refresh(session)
        except Exception:
            self.db.rollback()
            raise
        return self._session_response(session)

    def list_sessions(self, page: int, page_size: int) -> AgentSessionListResponse:
        rows, total = list_agent_sessions_page(self.db, page, page_size, self.user_id)
        return AgentSessionListResponse(
            items=[
                AgentSessionListItem(
                    session_id=row.id,
                    title=row.title,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                    last_message_preview=self._message_preview(row.last_message_content),
                    last_message_at=row.last_message_at,
                )
                for row in rows
            ],
            total=total,
            page=page,
            page_size=page_size,
        )

    def prepare_turn(self, session_id: UUID, turn_id: UUID, content: str) -> PreparedTurn:
        session = get_agent_session(self.db, session_id, self.user_id)
        if session is None:
            raise NotFoundError("Agent 会话不存在")

        existing = get_turn_messages(self.db, session_id, turn_id)
        user_message = next((item for item in existing if item.role == "user"), None)
        assistant_message = next((item for item in existing if item.role == "assistant"), None)

        if user_message is not None and user_message.content != content:
            raise ConflictError("turn_id 已用于其他消息，不能复用")
        if assistant_message is not None:
            return PreparedTurn(session_id, turn_id, content, assistant_message.content)
        if user_message is not None:
            raise ConflictError("该轮消息尚未完成，请使用新的 turn_id 重试")

        try:
            create_agent_message(
                self.db,
                session_id=session_id,
                turn_id=turn_id,
                role="user",
                content=content,
            )
            touch_agent_session(self.db, session)
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            # A concurrent request may have inserted the same turn. Re-read once;
            # unrelated integrity failures must not recurse indefinitely.
            session = get_agent_session(self.db, session_id, self.user_id)
            if session is None:
                raise NotFoundError("Agent 会话不存在")
            raced = get_turn_messages(self.db, session_id, turn_id)
            raced_user = next((item for item in raced if item.role == "user"), None)
            raced_assistant = next((item for item in raced if item.role == "assistant"), None)
            if raced_user is not None and raced_user.content != content:
                raise ConflictError("turn_id 已用于其他消息，不能复用")
            if raced_assistant is not None:
                return PreparedTurn(session_id, turn_id, content, raced_assistant.content)
            if raced_user is not None:
                raise ConflictError("该轮消息尚未完成，请使用新的 turn_id 重试")
            raise
        except Exception:
            self.db.rollback()
            raise

        return PreparedTurn(session_id, turn_id, content)

    async def stream_turn(self, graph, prepared: PreparedTurn) -> AsyncIterator[dict]:
        if prepared.replay_response is not None:
            yield {"type": "agent_started"}
            yield {"type": "agent_completed", "final_response": prepared.replay_response}
            return

        async for event in stream_agent(graph, str(prepared.session_id), prepared.message, self.user_id):
            if event.get("type") != "agent_completed":
                yield event
                continue

            try:
                create_agent_message(
                    self.db,
                    session_id=prepared.session_id,
                    turn_id=prepared.turn_id,
                    role="assistant",
                    content=str(event.get("final_response", "")),
                )
                session = get_agent_session(self.db, prepared.session_id, self.user_id)
                if session is not None:
                    touch_agent_session(self.db, session)
                self.db.commit()
            except Exception:
                self.db.rollback()
                logger.exception(
                    "Failed to persist final Agent response: session_id=%s turn_id=%s",
                    prepared.session_id,
                    prepared.turn_id,
                )
                yield {
                    "type": "agent_error",
                    "code": "MESSAGE_PERSISTENCE_ERROR",
                    "message": "回答保存失败，请稍后重试",
                }
                return

            yield event

    def get_history(self, session_id: UUID, limit: int = 30, before_id: UUID | None = None) -> HistoryResponse:
        session = get_agent_session(self.db, session_id, self.user_id)
        if session is None:
            raise NotFoundError("Agent 会话不存在")
        message_block = list_agent_messages(self.db, session_id, limit, before_id)
        return HistoryResponse(
            session_id=session.id,
            title=session.title,
            has_more=message_block.get("has_more", False),
            next_cursor=message_block.get("next_cursor", None),
            created_at=session.created_at,
            updated_at=session.updated_at,
            messages=[
                self._history_message(item)
                for item in message_block.get("items", [])
            ],
        )

    @staticmethod
    def _session_response(session: AgentSession) -> SessionResponse:
        return SessionResponse(
            session_id=session.id,
            title=session.title,
            created_at=session.created_at,
            updated_at=session.updated_at,
        )

    @staticmethod
    def _history_message(message: AgentMessage) -> HistoryMessage:
        return HistoryMessage(
            message_id=message.id,
            turn_id=message.turn_id,
            role=message.role,
            content=message.content,
            created_at=message.created_at,
        )

    @staticmethod
    def _message_preview(content: str | None) -> str | None:
        if content is None or len(content) <= 160:
            return content
        return f"{content[:160]}…"

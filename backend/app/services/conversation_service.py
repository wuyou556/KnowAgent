import hashlib
import logging
from dataclasses import dataclass
from typing import AsyncIterator
from uuid import UUID, uuid4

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
    DraftResponse,
    HistoryMessage,
    HistoryResponse,
    MessageAttachment,
    MessageDraft,
    SessionResponse,
)
from app.services.knowledge_service import KnowledgeService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AttachmentData:
    """已经保存到受控存储、等待绑定到用户消息的附件。"""

    filename: str
    size: int
    object_key: str
    content_hash: str
    message_id: UUID | None = None


@dataclass(frozen=True)
class PreparedTurn:
    session_id: UUID
    turn_id: UUID
    message: str
    attachment: AttachmentData | None = None
    replay_response: str | None = None
    message_id: UUID | None = None


class ConversationService:
    """Agent 会话、消息和消息附件的唯一协调者。"""

    def __init__(self, db: Session, user_id: UUID):
        self.db = db
        self.user_id = user_id
        self.knowledge = KnowledgeService(db, user_id)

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

    async def stage_attachment(self, session_id: UUID, filename: str, content: bytes) -> AttachmentData:
        """校验并保存附件；数据库消息成功创建后才成为正式消息附件。"""
        self._assert_session(session_id)
        self.knowledge._validate_filename(filename)
        self.knowledge._validate_size(content)
        self.knowledge._validate_encoding(content)
        content_hash = self.knowledge._calculate_hash(content)
        key = f"users/{self.user_id}/agent-messages/{session_id}/{uuid4()}.md"
        await self.knowledge.storage.save(key, content)
        return AttachmentData(
            filename=filename,
            size=len(content),
            object_key=key,
            content_hash=content_hash,
        )

    async def discard_attachment(self, attachment: AttachmentData | None) -> None:
        if attachment is not None:
            await self.knowledge.storage.delete(attachment.object_key)

    def prepare_turn(
        self,
        session_id: UUID,
        turn_id: UUID,
        content: str,
        attachment: AttachmentData | None = None,
    ) -> PreparedTurn:
        session = get_agent_session(self.db, session_id, self.user_id)
        if session is None:
            raise NotFoundError("Agent 会话不存在")

        existing = get_turn_messages(self.db, session_id, turn_id)
        user_message = next((item for item in existing if item.role == "user"), None)
        assistant_message = next((item for item in existing if item.role == "assistant"), None)
        if user_message is not None and attachment is None:
            attachment = self._attachment_from_message(user_message)

        if user_message is not None and (
            user_message.content != content
            or self._attachment_fingerprint(user_message) != self._attachment_fingerprint(attachment)
        ):
            raise ConflictError("turn_id 已用于其他消息，不能复用")
        if assistant_message is not None:
            return PreparedTurn(session_id, turn_id, content, attachment, assistant_message.content, user_message.id if user_message else None)
        if user_message is not None:
            raise ConflictError("该轮消息尚未完成，请使用新的 turn_id 重试")

        try:
            user_message = create_agent_message(
                self.db,
                session_id=session_id,
                turn_id=turn_id,
                role="user",
                content=content,
                attachment_name=attachment.filename if attachment else None,
                attachment_size=attachment.size if attachment else None,
                attachment_object_key=attachment.object_key if attachment else None,
                attachment_content_hash=attachment.content_hash if attachment else None,
            )
            touch_agent_session(self.db, session)
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            session = get_agent_session(self.db, session_id, self.user_id)
            if session is None:
                raise NotFoundError("Agent 会话不存在")
            raced = get_turn_messages(self.db, session_id, turn_id)
            raced_user = next((item for item in raced if item.role == "user"), None)
            raced_assistant = next((item for item in raced if item.role == "assistant"), None)
            if raced_user is not None and (
                raced_user.content != content
                or self._attachment_fingerprint(raced_user) != self._attachment_fingerprint(attachment)
            ):
                raise ConflictError("turn_id 已用于其他消息，不能复用")
            if raced_assistant is not None:
                return PreparedTurn(session_id, turn_id, content, attachment, raced_assistant.content, raced_user.id if raced_user else None)
            if raced_user is not None:
                raise ConflictError("该轮消息尚未完成，请使用新的 turn_id 重试")
            raise
        except Exception:
            self.db.rollback()
            raise

        if attachment is not None:
            attachment = AttachmentData(
                message_id=user_message.id,
                filename=attachment.filename,
                size=attachment.size,
                object_key=attachment.object_key,
                content_hash=attachment.content_hash,
            )
        return PreparedTurn(session_id, turn_id, content, attachment, None, getattr(user_message, "id", None))

    async def stream_turn(self, graph, prepared: PreparedTurn) -> AsyncIterator[dict]:
        if prepared.replay_response is not None:
            yield {"type": "agent_started"}
            yield {"type": "agent_completed", "final_response": prepared.replay_response}
            return

        if prepared.attachment is None:
            events = stream_agent(graph, str(prepared.session_id), prepared.message, self.user_id)
        else:
            events = stream_agent(
                graph,
                str(prepared.session_id),
                prepared.message,
                self.user_id,
                attachment=prepared.attachment,
            )
        draft_data: dict | None = None
        async for event in events:
            if event.get("type") == "draft_ready":
                draft_data = event
                continue
            if event.get("type") != "agent_completed":
                yield event
                continue

            try:
                assistant_message = create_agent_message(
                    self.db,
                    session_id=prepared.session_id,
                    turn_id=prepared.turn_id,
                    role="assistant",
                    content=str(event.get("final_response", "")),
                    draft_markdown=draft_data.get("draft_markdown") if draft_data else None,
                    draft_revision=draft_data.get("revision", 1) if draft_data else None,
                    draft_status=draft_data.get("status", "awaiting_review") if draft_data else None,
                    draft_error=draft_data.get("error") if draft_data else None,
                )
                session = get_agent_session(self.db, prepared.session_id, self.user_id)
                if session is not None:
                    touch_agent_session(self.db, session)
                self.db.commit()
            except Exception:
                self.db.rollback()
                logger.exception(
                    "保存 Agent 回答失败：session_id=%s turn_id=%s",
                    prepared.session_id,
                    prepared.turn_id,
                )
                yield {
                    "type": "agent_error",
                    "code": "MESSAGE_PERSISTENCE_ERROR",
                    "message": "回答保存失败，请稍后重试",
                }
                return

            if draft_data is not None:
                saved = get_turn_messages(self.db, prepared.session_id, prepared.turn_id)
                assistant = next((item for item in saved if item.role == "assistant"), None)
                if assistant is not None:
                    yield {
                        "type": "draft_ready",
                        "message_id": str(assistant.id),
                        "revision": assistant.draft_revision or 1,
                        "status": assistant.draft_status or "awaiting_review",
                        "draft_markdown": assistant.draft_markdown or "",
                    }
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
            next_cursor=message_block.get("next_cursor"),
            created_at=session.created_at,
            updated_at=session.updated_at,
            messages=[self._history_message(item) for item in message_block.get("items", [])],
        )

    def _assert_session(self, session_id: UUID) -> None:
        if get_agent_session(self.db, session_id, self.user_id) is None:
            raise NotFoundError("Agent 会话不存在")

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
        attachment = None
        attachment_name = getattr(message, "attachment_name", None)
        attachment_size = getattr(message, "attachment_size", None)
        if attachment_name is not None and attachment_size is not None:
            attachment = MessageAttachment(filename=attachment_name, size=attachment_size)
        draft_markdown = getattr(message, "draft_markdown", None)
        draft = None
        if draft_markdown is not None:
            draft = MessageDraft(
                markdown=draft_markdown,
                revision=getattr(message, "draft_revision", None) or 1,
                status=getattr(message, "draft_status", None) or "awaiting_review",
                error=getattr(message, "draft_error", None),
                confirmed_revision=getattr(message, "draft_confirmed_revision", None),
            )
        return HistoryMessage(
            message_id=message.id,
            turn_id=message.turn_id,
            role=message.role,
            content=message.content,
            created_at=message.created_at,
            attachment=attachment,
            draft=draft,
        )

    @staticmethod
    def _message_preview(content: str | None) -> str | None:
        if content is None or len(content) <= 160:
            return content
        return f"{content[:160]}…"

    @staticmethod
    def _attachment_from_message(message: AgentMessage) -> AttachmentData | None:
        name = getattr(message, "attachment_name", None)
        size = getattr(message, "attachment_size", None)
        object_key = getattr(message, "attachment_object_key", None)
        content_hash = getattr(message, "attachment_content_hash", None)
        if not all((name, size, object_key, content_hash)):
            return None
        return AttachmentData(
            filename=name,
            size=size,
            object_key=object_key,
            content_hash=content_hash,
            message_id=message.id,
        )

    @staticmethod
    def _attachment_fingerprint(value: AgentMessage | AttachmentData | None) -> tuple[str, int, str] | None:
        if value is None:
            return None
        if hasattr(value, "attachment_name"):
            name = getattr(value, "attachment_name", None)
            size = getattr(value, "attachment_size", None)
            digest = getattr(value, "attachment_content_hash", None)
            if name is None or size is None or digest is None:
                return None
            return name, size, digest
        if hasattr(value, "filename") and hasattr(value, "size") and hasattr(value, "content_hash"):
            return value.filename, value.size, value.content_hash
        return None

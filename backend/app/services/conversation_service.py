import logging
from asyncio import CancelledError, to_thread
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import AsyncIterator
from uuid import UUID, uuid4

from langchain_core.messages import ToolMessage
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.context import ATTACHMENT_INLINE_LIMIT
from app.agent.service import compact_agent_context, stream_agent
from app.crud.agent import (
    acquire_agent_session_lock,
    acquire_agent_stream_lock,
    create_agent_message,
    create_agent_session,
    get_agent_session,
    get_agent_message,
    get_turn_messages,
    list_agent_messages,
    list_agent_sessions_page,
    touch_agent_session,
)
from app.crud.conversation_summary import load_summary_batch
from app.exceptions import ConflictError, NotFoundError
from app.models.agent import AgentMessage, AgentRun, AgentSession, ConversationSummaryProposal, DocumentImportTask
from app.schemas.chat import (
    AgentSessionListItem,
    AgentSessionListResponse,
    HistoryMessage,
    HistoryResponse,
    MessageAttachment,
    MessageDraft,
    SummaryProposal,
    SessionResponse,
)
from app.services.chat_image import (
    image_content_parts,
    image_data_url,
    read_session_image,
    session_attachment_prefix,
    validate_chat_image,
)
from app.services.chat_pdf import ChatPdfFiles, PURPOSE, ensure_session_pdf, valid_file_id, validate_chat_pdf
from app.services.document_parsing.attachment import attachment_source_type, source_type_for_filename, validate_attachment
from app.services.knowledge_service import KnowledgeService
from app.workflows.knowledge_import.schemas.common import ImportSourceType

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AttachmentData:
    """已经保存到受控存储、等待绑定到用户消息的附件。"""

    filename: str
    size: int
    object_key: str
    content_hash: str
    message_id: UUID | None = None
    attachment_id: UUID = field(default_factory=uuid4)
    model_text: str | None = field(default=None, repr=False)
    source_type: ImportSourceType = ImportSourceType.MARKDOWN
    model_image_url: str | None = field(default=None, repr=False)
    model_pdf_id: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class PreparedTurn:
    session_id: UUID
    turn_id: UUID
    message: str
    attachment: AttachmentData | None = None
    replay_response: str | None = None
    message_id: UUID | None = None
    retry_pdf: bool = False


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

    async def delete_session(self, session_id: UUID, checkpointer) -> None:
        session = get_agent_session(self.db, session_id, self.user_id, include_deleting=True)
        if session is None:
            raise NotFoundError("Agent 会话不存在")
        try:
            if not acquire_agent_session_lock(self.db, session_id, shared=False):
                raise ConflictError("会话正在处理消息或导入任务，请稍后删除")
            session = get_agent_session(self.db, session_id, self.user_id, include_deleting=True)
            if session is None:
                raise NotFoundError("Agent 会话不存在")
            active = self.db.scalar(select(AgentRun.id).where(
                AgentRun.session_id == session_id, AgentRun.status.in_(("queued", "running")),
            ).limit(1))
            if active is not None:
                raise ConflictError("会话正在处理消息，请稍后删除")
            if not session.deleting:
                # 先保存删除状态。外部资源清理中断后，可以再次调用删除接口继续。
                session.deleting = True
                self.db.commit()
                if not acquire_agent_session_lock(self.db, session_id, shared=False):
                    raise ConflictError("会话正在删除，请稍后重试")
                session = get_agent_session(self.db, session_id, self.user_id, include_deleting=True)
                if session is None:
                    return
            task_ids = self.db.scalars(select(DocumentImportTask.id).where(
                DocumentImportTask.session_id == session_id,
            )).all()
            attachments = self.db.scalars(select(AgentMessage.attachments).where(
                AgentMessage.session_id == session_id, AgentMessage.role == "user",
            )).yield_per(50)
            file_ids = {
                item["provider_file_id"] for items in attachments for item in items
                if attachment_source_type(item) == ImportSourceType.PDF and valid_file_id(item.get("provider_file_id"))
            }
            if file_ids:
                files = ChatPdfFiles()
                for file_id in sorted(file_ids):
                    await files.delete(file_id)
            await checkpointer.adelete_thread(f"{self.user_id}:{session_id}")
            for task_id in task_ids:
                await checkpointer.adelete_thread(f"knowledge-import:{task_id}")
            await self.knowledge.storage.delete_directory_files(session_attachment_prefix(self.user_id, session_id))
            self.db.delete(session)
            self.db.commit()
        except (Exception, CancelledError):
            self.db.rollback()
            raise

    async def get_image(self, session_id: UUID, message_id: UUID) -> tuple[str, bytes]:
        _, mime, content = await read_session_image(
            self.db, self.knowledge.storage, self.user_id, session_id, message_id,
        )
        return mime, content

    async def stage_attachment(self, session_id: UUID, filename: str, content: bytes) -> AttachmentData:
        """校验并保存附件；数据库消息成功创建后才成为正式消息附件。"""
        self._assert_session(session_id)
        if not acquire_agent_session_lock(self.db, session_id, shared=True):
            raise ConflictError("会话正在删除，请稍后重试")
        self._assert_session(session_id)
        image_url = None
        if source_type_for_filename(filename) == ImportSourceType.IMAGE:
            image_url = image_data_url(validate_chat_image(filename, content), content)
        source_type, markdown = validate_attachment(filename, content)
        content_hash = self.knowledge._calculate_hash(content)
        suffix = Path(filename).suffix.lower()
        key = f"{session_attachment_prefix(self.user_id, session_id)}/{uuid4()}{suffix}"
        await self.knowledge.storage.save(key, content)
        return AttachmentData(
            filename=filename,
            size=len(content),
            object_key=key,
            content_hash=content_hash,
            model_text=markdown if len(content) < ATTACHMENT_INLINE_LIMIT else None,
            source_type=source_type,
            model_image_url=image_url,
        )

    async def discard_attachment(self, attachment: AttachmentData | None) -> None:
        if attachment is not None:
            await self.knowledge.storage.delete(attachment.object_key)

    async def prepare_pdf_turn(
        self, session_id: UUID, turn_id: UUID, text: str, filename: str, content: bytes,
    ) -> PreparedTurn:
        """在保存消息和进入主图前校验 PDF 并获取远端引用。"""
        self._assert_session(session_id)
        await to_thread(validate_chat_pdf, content)
        if not acquire_agent_session_lock(self.db, session_id, shared=True):
            raise ConflictError("会话正在删除，请稍后重试")
        if not acquire_agent_stream_lock(self.db, session_id):
            raise ConflictError("会话正在处理消息，请稍后重试")
        self._assert_session(session_id)
        files = ChatPdfFiles()
        existing = get_turn_messages(self.db, session_id, turn_id)
        user_message = next((item for item in existing if item.role == "user"), None)
        if user_message is not None:
            fingerprint = (filename, len(content), self.knowledge._calculate_hash(content))
            if user_message.content != text or self._attachment_fingerprint(user_message) != fingerprint:
                raise ConflictError("turn_id 已用于其他消息，不能复用")
            assistant = next((item for item in existing if item.role == "assistant"), None)
            if assistant is not None:
                return PreparedTurn(session_id, turn_id, text, replay_response=assistant.content, message_id=user_message.id)
            attachment = self._attachment_from_message(user_message)
            message_id = user_message.id
            _, file_id = await ensure_session_pdf(self.db, self.knowledge.storage, files, self.user_id, session_id, message_id)
            return PreparedTurn(
                session_id, turn_id, text, replace(attachment, model_pdf_id=file_id), message_id=message_id, retry_pdf=True,
            )

        attachment = await self.stage_attachment(session_id, filename, content)
        file_id = None
        try:
            file_id = await files.upload(content)
            prepared = self.prepare_turn(session_id, turn_id, text, replace(attachment, model_pdf_id=file_id))
            if prepared.replay_response is None:
                return prepared
        except (Exception, CancelledError):
            await self._discard_pdf_upload(attachment, files, file_id)
            raise
        await self._discard_pdf_upload(attachment, files, file_id)
        return prepared

    async def _discard_pdf_upload(self, attachment: AttachmentData, files: ChatPdfFiles, file_id: str | None) -> None:
        try:
            await self.discard_attachment(attachment)
        except OSError:
            logger.exception("未绑定的本地 PDF 清理失败")
        if file_id is not None:
            await files.discard(file_id)

    def prepare_turn(
        self,
        session_id: UUID,
        turn_id: UUID,
        content: str,
        attachment: AttachmentData | None = None,
        *, commit: bool = True,
    ) -> PreparedTurn:
        if not acquire_agent_session_lock(self.db, session_id, shared=True):
            raise ConflictError("会话正在删除，请稍后重试")
        session = get_agent_session(self.db, session_id, self.user_id)
        if session is None:
            raise NotFoundError("Agent 会话不存在")

        existing = get_turn_messages(self.db, session_id, turn_id)
        user_message = next((item for item in existing if item.role == "user"), None)
        assistant_message = next((item for item in existing if item.role == "assistant"), None)
        if user_message is not None and attachment is None:
            attachment = self._attachment_from_message(user_message)
            if attachment and attachment.source_type == ImportSourceType.PDF and assistant_message is None:
                raise ConflictError("重试这轮对话时，请附带原 PDF")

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
                content_parts=(
                    image_content_parts(content, attachment.attachment_id)
                    if attachment and attachment.source_type == ImportSourceType.IMAGE else None
                ),
                attachments=[{
                    "attachment_id": str(attachment.attachment_id), "filename": attachment.filename,
                    "source_type": attachment.source_type.value, "size": attachment.size,
                    "object_key": attachment.object_key, "content_hash": attachment.content_hash,
                    **({"provider_file_id": attachment.model_pdf_id, "provider_purpose": PURPOSE}
                       if attachment.model_pdf_id else {}),
                }] if attachment else [],
            )
            message_id = user_message.id
            touch_agent_session(self.db, session)
            if commit:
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
            attachment = replace(attachment, message_id=message_id)
        return PreparedTurn(session_id, turn_id, content, attachment, None, message_id)

    def _stream_lock_error(self, session_id: UUID) -> dict | None:
        # 聊天和手动压缩互斥，同时持有会话共享锁保护原件和检查点。
        if not acquire_agent_session_lock(self.db, session_id, shared=True) or not get_agent_session(
            self.db, session_id, self.user_id,
        ):
            return {"type": "agent_error", "code": "AGENT_SESSION_CONFLICT", "message": "会话已删除或正在删除"}
        if not acquire_agent_stream_lock(self.db, session_id):
            return {"type": "agent_error", "code": "AGENT_SESSION_BUSY", "message": "会话正在处理消息，请稍后重试"}
        return None

    async def stream_compaction(self, graph, session_id: UUID) -> AsyncIterator[dict]:
        try:
            event = self._stream_lock_error(session_id)
            if event is None:
                event = await compact_agent_context(graph, self.user_id, session_id)
        finally:
            self.db.rollback()
        yield event

    async def stream_turn(self, graph, prepared: PreparedTurn) -> AsyncIterator[dict]:
        if error := self._stream_lock_error(prepared.session_id):
            yield error
            return
        if prepared.retry_pdf:
            # 重试等待流锁的间隙内，原请求可能已经保存回答。
            messages = get_turn_messages(self.db, prepared.session_id, prepared.turn_id)
            assistant = next((item for item in messages if item.role == "assistant"), None)
            if assistant is not None:
                prepared = replace(prepared, replay_response=assistant.content)
        async with aclosing(self._stream_turn(graph, prepared)) as events:
            async for event in events:
                yield event

    async def _stream_turn(self, graph, prepared: PreparedTurn, *, save_completed=None, run_id=None) -> AsyncIterator[dict]:
        if prepared.replay_response is not None:
            yield {"type": "agent_started", "message_id": str(prepared.message_id) if prepared.message_id else None}
            assistant = next((item for item in get_turn_messages(self.db, prepared.session_id, prepared.turn_id)
                              if item.role == "assistant"), None)
            if assistant is not None and getattr(assistant, "is_summary_turn", False):
                proposal_id = self.db.scalar(select(ConversationSummaryProposal.id).where(
                    ConversationSummaryProposal.session_id == prepared.session_id,
                    ConversationSummaryProposal.summary_message_id == assistant.id,
                ))
                if proposal_id is not None:
                    yield self._summary_event(assistant.id, proposal_id)
            yield {"type": "agent_completed", "final_response": prepared.replay_response}
            return

        def summary_loader():
            return load_summary_batch(self.db, self.user_id, prepared.session_id, prepared.message_id)

        summary_options = {"summary_loader": summary_loader} if prepared.message_id is not None else {}
        if save_completed is not None:
            summary_options.update(message_id=prepared.message_id, run_id=run_id,
                                   recover_draft=lambda message_id, call: self._recover_draft_tool(prepared.session_id, message_id, call))
        if prepared.attachment is None:
            events = stream_agent(graph, str(prepared.session_id), prepared.message, self.user_id, **summary_options)
        else:
            events = stream_agent(
                graph,
                str(prepared.session_id),
                prepared.message,
                self.user_id,
                attachment=prepared.attachment,
                **summary_options,
                **({"retry_pdf": True} if prepared.retry_pdf else {}),
            )
        draft_data: dict | None = None
        summary_batch: dict | None = None
        async with aclosing(events) as stream:
            async for event in stream:
                if event.get("type") == "agent_started" and prepared.message_id:
                    event = event | {"message_id": str(prepared.message_id)}
                if event.get("type") == "summary_batch":
                    summary_batch = event
                    continue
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
                    )
                    if draft_data is not None:
                        task = self.db.execute(
                            select(DocumentImportTask)
                            .join(AgentSession, AgentSession.id == DocumentImportTask.session_id)
                            .where(
                                DocumentImportTask.id == UUID(draft_data["task_id"]),
                                DocumentImportTask.session_id == prepared.session_id,
                                DocumentImportTask.source_message_id == UUID(draft_data["source_message_id"]),
                                AgentSession.user_id == self.user_id,
                            )
                            .with_for_update(of=DocumentImportTask)
                        ).scalar_one_or_none()
                        if task is None:
                            raise ValueError("导入任务不存在")
                        task.display_message_id = assistant_message.id
                    session = get_agent_session(self.db, prepared.session_id, self.user_id)
                    proposal_id = None
                    if summary_batch is not None:
                        request_message = self.db.get(AgentMessage, prepared.message_id)
                        if session is None or request_message is None or request_message.session_id != session.id:
                            raise RuntimeError("总结请求消息不存在")
                        request_message.is_summary_turn = assistant_message.is_summary_turn = True
                        if summary_batch["message_ids"] and summary_batch["cursor_id"]:
                            proposal_id = uuid4()
                            self.db.add(ConversationSummaryProposal(
                                id=proposal_id, session_id=session.id, request_message_id=request_message.id,
                                summary_message_id=assistant_message.id, message_ids=summary_batch["message_ids"],
                            ))
                            session.summary_cursor_id = UUID(summary_batch["cursor_id"])
                    assistant_id = assistant_message.id if proposal_id is not None else None
                    if session is not None:
                        touch_agent_session(self.db, session)
                    if save_completed is not None:
                        result = {"message_id": str(assistant_message.id)}
                        if draft_data is not None:
                            result["draft_task_id"] = str(task.id)
                        if proposal_id is not None:
                            result["proposal_id"] = str(proposal_id)
                        save_completed(self.db, result)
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

                if save_completed is not None:
                    yield event
                    return
                if proposal_id is not None:
                    yield self._summary_event(assistant_id, proposal_id)
                if draft_data is not None:
                    saved = get_turn_messages(self.db, prepared.session_id, prepared.turn_id)
                    assistant = next((item for item in saved if item.role == "assistant"), None)
                    if assistant is not None:
                        yield {
                            "type": "draft_ready",
                            "task_id": str(task.id),
                            "message_id": str(assistant.id),
                            "revision": draft_data.get("revision", 1),
                            "status": draft_data.get("status", "awaiting_review"),
                            "draft_markdown": draft_data["draft_markdown"],
                        }
                yield event

    def _recover_draft_tool(self, session_id: UUID, message_id: str, call) -> ToolMessage | None:
        try:
            message_id = UUID(message_id)
            source_id = UUID(call["args"]["source_message_id"])
        except (TypeError, ValueError, KeyError):
            return None
        try:
            draft = self.db.scalar(select(DocumentImportTask).join(AgentRun, AgentRun.id == DocumentImportTask.origin_run_id).where(
                AgentRun.session_id == session_id, AgentRun.message_id == message_id,
                DocumentImportTask.origin_tool_call_id == call["id"],
                DocumentImportTask.source_message_id == source_id,
                DocumentImportTask.draft_markdown.is_not(None),
            ).order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).limit(1))
            if draft is not None:
                return ToolMessage(tool_call_id=call["id"], name=call["name"],
                                   content="文档已生成知识草稿，请以已保存的草稿状态为准。")
        finally:
            self.db.rollback()
        return None

    @staticmethod
    def _summary_event(message_id: UUID, proposal_id: UUID) -> dict:
        return {"type": "summary_proposal", "proposal_id": str(proposal_id), "message_id": str(message_id)}

    def get_history(self, session_id: UUID, limit: int = 30, before_id: UUID | None = None) -> HistoryResponse:
        session = get_agent_session(self.db, session_id, self.user_id)
        if session is None:
            raise NotFoundError("Agent 会话不存在")
        message_block = list_agent_messages(self.db, session_id, limit, before_id)
        rows = message_block.get("items", [])
        task_map = self._history_drafts(session_id, rows)
        assistant_ids = [item.id for item in rows if item.role == "assistant" and getattr(item, "is_summary_turn", False)]
        proposals = dict(self.db.execute(select(
            ConversationSummaryProposal.summary_message_id, ConversationSummaryProposal.id,
        ).where(
            ConversationSummaryProposal.session_id == session_id,
            ConversationSummaryProposal.summary_message_id.in_(assistant_ids),
        )).all()) if assistant_ids else {}
        return HistoryResponse(
            session_id=session.id,
            title=session.title,
            has_more=message_block.get("has_more", False),
            next_cursor=message_block.get("next_cursor"),
            created_at=session.created_at,
            updated_at=session.updated_at,
            messages=[self._history_message(item, task_map.get(item.id), proposals.get(item.id)) for item in rows],
        )

    def get_history_message(self, session_id: UUID, message_id: UUID) -> HistoryMessage:
        self._assert_session(session_id)
        row = get_agent_message(self.db, session_id, message_id)
        if row is None:
            raise NotFoundError("消息不存在")
        task = self._history_drafts(session_id, [row]).get(message_id)
        proposal_id = self.db.scalar(select(ConversationSummaryProposal.id).where(
            ConversationSummaryProposal.summary_message_id == message_id,
        )) if row.is_summary_turn else None
        return self._history_message(row, task, proposal_id)

    def _history_drafts(self, session_id: UUID, rows: list) -> dict:
        ids = [row.id for row in rows]
        if not ids:
            return {}
        tasks = self.db.execute(select(DocumentImportTask).where(
            DocumentImportTask.session_id == session_id,
            DocumentImportTask.display_message_id.in_(ids),
        ).order_by(DocumentImportTask.created_at, DocumentImportTask.id)).scalars().all()
        return {task.display_message_id: task for task in tasks if task.draft_markdown is not None}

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
    def _history_message(
        message: AgentMessage, task: DocumentImportTask | None = None, proposal_id: UUID | None = None,
    ) -> HistoryMessage:
        attachment = None
        items = getattr(message, "attachments", None) or []
        attachment_name = items[0].get("filename") if items else None
        attachment_size = items[0].get("size") if items else None
        if attachment_name is not None and attachment_size is not None:
            attachment = MessageAttachment(filename=attachment_name, size=attachment_size)
        content_parts = getattr(message, "content_parts", None)
        if items and attachment_source_type(items[0]) == ImportSourceType.IMAGE:
            if items[0].get("purged"):
                content_parts = None
            elif content_parts is None and items[0].get("attachment_id"):
                content_parts = image_content_parts(message.content, items[0]["attachment_id"])
        draft = None
        if task is not None:
            draft = MessageDraft(
                task_id=task.id,
                markdown=task.draft_markdown,
                revision=task.draft_revision,
                status=task.status,
                error=task.error_message,
                confirmed_revision=task.confirmed_revision,
                review_items=task.review_items,
            )
        return HistoryMessage(
            message_id=message.id,
            turn_id=message.turn_id,
            role=message.role,
            content=message.content,
            content_parts=content_parts,
            created_at=message.created_at,
            attachment=attachment,
            draft=draft,
            summary_proposal=SummaryProposal(proposal_id=proposal_id) if proposal_id else None,
        )

    @staticmethod
    def _message_preview(content: str | None) -> str | None:
        if content is None or len(content) <= 160:
            return content
        return f"{content[:160]}…"

    @staticmethod
    def _attachment_from_message(message: AgentMessage) -> AttachmentData | None:
        items = getattr(message, "attachments", None) or []
        item = items[0] if items else {}
        name = item.get("filename")
        size = item.get("size")
        object_key = item.get("object_key")
        content_hash = item.get("content_hash")
        source_type = attachment_source_type(item)
        if source_type is None or not all((name, size, object_key, content_hash)):
            return None
        return AttachmentData(
            filename=name,
            size=size,
            object_key=object_key,
            content_hash=content_hash,
            message_id=message.id,
            attachment_id=UUID(item["attachment_id"]),
            source_type=source_type,
        )

    @staticmethod
    def _attachment_fingerprint(value: AgentMessage | AttachmentData | None) -> tuple[str, int, str] | None:
        if value is None:
            return None
        if hasattr(value, "attachments"):
            items = value.attachments or []
            item = items[0] if items else {}
            name = item.get("filename")
            size = item.get("size")
            digest = item.get("content_hash")
            if name is None or size is None or digest is None:
                return None
            return name, size, digest
        if hasattr(value, "filename") and hasattr(value, "size") and hasattr(value, "content_hash"):
            return value.filename, value.size, value.content_hash
        return None

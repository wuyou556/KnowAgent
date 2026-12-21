"""调度独立知识导入工作流。"""

import logging
from asyncio import CancelledError
from uuid import UUID, uuid4

from langgraph.types import Command
from sqlalchemy import func, select

from app.agent.context import ATTACHMENT_INLINE_LIMIT
from app.crud.agent import acquire_agent_session_lock, get_agent_session, iter_agent_attachments
from app.crud.conversation_summary import get_summary_proposal
from app.database import SessionLocal
from app.exceptions import ConflictError, KnowAgentError, NotFoundError
from app.models.agent import AgentMessage, AgentSession, DocumentImportTask
from app.schemas.chat import DocumentImportTaskResponse, MessageDraft
from app.schemas.import_review import ImportItemEdit
from app.services.document_parsing.attachment import attachment_source_type, upload_limit
from app.services.knowledge_service import KnowledgeService
from app.workflows.knowledge_import.schemas.common import (
    ImportFeedback,
    ImportSourceStatus,
    ImportSourceType,
    KnowledgeImportInput,
)

logger = logging.getLogger(__name__)

_ACTIVE_STATUSES = (
    ImportSourceStatus.PARSING,
    ImportSourceStatus.AWAITING_REVIEW,
    ImportSourceStatus.IMPORTING,
)
_REVIEW_STATUSES = (ImportSourceStatus.AWAITING_REVIEW, ImportSourceStatus.FAILED)
_UNAVAILABLE = "文档导入暂时不可用，请稍后重试"


def _task_lock_key(task_id: UUID) -> int:
    return int.from_bytes(task_id.bytes[:8], byteorder="big", signed=True)


class DocumentImportApplicationService:
    """以当前用户和会话的身份启动或恢复单文档导入。"""

    def __init__(self, graph, user_id: UUID, session_id: UUID):
        if graph.checkpointer is None:
            raise ValueError("文档导入工作流需要配置检查点")
        self.graph = graph
        self.user_id = user_id
        self.session_id = session_id

    @staticmethod
    def list_attachments(
        user_id: UUID, session_id: UUID, filename: str | None = None,
        *, source_type: ImportSourceType | None = None, page: int | None = None,
    ) -> dict:
        """列出会话附件供图片问答和文档导入共用。"""
        keyword = (filename or "").strip().casefold()
        items = []
        all_candidates = source_type in (ImportSourceType.IMAGE, ImportSourceType.PDF) and page is None
        page = page or 1
        skipped = 0
        with SessionLocal() as db:
            for message_id, created_at, attachments, text in iter_agent_attachments(db, user_id, session_id):
                if len(attachments) != 1:
                    continue
                attachment = attachments[0]
                name = attachment.get("filename", "")
                kind = attachment_source_type(attachment)
                if kind is None or (source_type is not None and kind != source_type):
                    continue
                if keyword and keyword not in name.casefold():
                    continue
                if skipped < (page - 1) * 20:
                    skipped += 1
                    continue
                size = attachment.get("size")
                items.append({
                    "source_message_id": str(message_id),
                    "filename": name,
                    "source_type": kind.value,
                    "size": size,
                    "created_at": created_at.isoformat(),
                    "message_preview": text[:160],
                    "can_import": not attachment.get("purged") and isinstance(size, int) and 0 < size <= upload_limit()
                    and (kind != ImportSourceType.MARKDOWN or size < ATTACHMENT_INLINE_LIMIT),
                    "original_available": not attachment.get("purged") and bool(attachment.get("object_key")),
                })
                if not all_candidates and len(items) == 21:
                    break
        if all_candidates:
            return {"items": items, "has_more": False, "next_page": None}
        has_more = len(items) > 20
        return {"items": items[:20], "has_more": has_more, "next_page": page + 1 if has_more else None}

    async def start(self, source_message_id: UUID, *, run_id: UUID | None = None, tool_call_id: str | None = None) -> dict:
        # 任务初始化提交后，保护锁仍覆盖整个子图执行。
        with SessionLocal() as guard:
            try:
                self._guard_session(guard)
            except NotFoundError:
                return self._unavailable_source(source_message_id, "附件消息不存在或附件不可用")
            return await self._start(source_message_id, run_id, tool_call_id)

    def _guard_session(self, db) -> None:
        if not acquire_agent_session_lock(db, self.session_id, shared=True):
            raise ConflictError("会话正在删除，请稍后重试")
        if get_agent_session(db, self.session_id, self.user_id) is None:
            raise NotFoundError("Agent 会话不存在")

    async def _start(self, source_message_id: UUID, run_id: UUID | None, tool_call_id: str | None) -> dict:
        task_id = uuid4()
        try:
            with SessionLocal() as db:
                # 锁住来源消息，避免并发工具调用为同一个附件创建多个进行中的任务。
                message = db.execute(
                    select(AgentMessage)
                    .join(AgentSession, AgentSession.id == AgentMessage.session_id)
                    .where(
                        AgentMessage.id == source_message_id,
                        AgentMessage.session_id == self.session_id,
                        AgentMessage.role == "user",
                        AgentSession.user_id == self.user_id,
                    )
                    .with_for_update(of=AgentMessage)
                ).scalar_one_or_none()
                attachments = message.attachments if message is not None else []
                # 当前仅支持单文件
                if len(attachments) != 1 or attachments[0].get("purged"):
                    return self._unavailable_source(source_message_id, "附件消息不存在或附件不可用")
                attachment = attachments[0]
                attachment_id = UUID(attachment["attachment_id"])
                kind = attachment_source_type(attachment)
                if run_id is not None and tool_call_id is not None:
                    original = db.scalar(select(DocumentImportTask).where(
                        DocumentImportTask.origin_run_id == run_id,
                        DocumentImportTask.origin_tool_call_id == tool_call_id,
                    ))
                    if original is not None:
                        if original.source_message_id != source_message_id:
                            raise ConflictError("该工具调用已关联其他附件")
                        return self._start_result(self._task_response(original))
                # 同一来源只允许一个进行中的任务，已结束任务保留原件供聊天。
                latest_task = db.scalars(
                    select(DocumentImportTask)
                    .where(
                        DocumentImportTask.session_id == self.session_id,
                        DocumentImportTask.source_message_id == source_message_id,
                        DocumentImportTask.source_attachment_id == attachment_id,
                    )
                    .order_by(DocumentImportTask.created_at.desc(), DocumentImportTask.id.desc())
                    .limit(1)
                ).first()
                if latest_task is not None and (
                    latest_task.status in _ACTIVE_STATUSES
                    or (latest_task.status == ImportSourceStatus.FAILED and latest_task.draft_revision is not None)
                ):
                    return self._start_result(self._task_response(latest_task))
                if latest_task is not None and latest_task.status == ImportSourceStatus.FAILED:
                    if db.get_bind().dialect.name == "postgresql" and not db.scalar(
                        select(func.pg_try_advisory_xact_lock(_task_lock_key(latest_task.id)))
                    ):
                        return self._unavailable_source(source_message_id, "导入任务正在处理，请稍后重试")
                    db.refresh(latest_task)
                    if latest_task.status in _ACTIVE_STATUSES:
                        return self._start_result(self._task_response(latest_task))
                if latest_task is not None and latest_task.status in (ImportSourceStatus.COMPLETED, ImportSourceStatus.CANCELLED):
                    return self._unavailable_source(source_message_id, "该附件已有结束的导入任务，请重新上传以再次导入")

                task = DocumentImportTask(
                    id=task_id,
                    session_id=self.session_id,
                    source_message_id=source_message_id,
                    source_attachment_id=attachment_id,
                    origin_run_id=run_id,
                    origin_tool_call_id=tool_call_id,
                    status=ImportSourceStatus.PARSING.value,
                )
                db.add(task)
                request = self._workflow_input(task, kind)
                db.commit()

            result = await self.graph.ainvoke({"input": request}, config=self._workflow_config(task_id))
            # 以外部事务表作为业务数据标准,checkpointer只作为graph内部数据流转
            response = await self.get(task_id)
            if response.status == ImportSourceStatus.FAILED or (
                response.status == ImportSourceStatus.AWAITING_REVIEW and result.get("__interrupt__")
            ):
                return self._start_result(response)
            raise RuntimeError("导入工作流未返回预期的草稿或失败状态")
        except (Exception, CancelledError) as exc:
            self._mark_failed(task_id, ImportSourceStatus.PARSING)
            if isinstance(exc, CancelledError):
                raise
            logger.exception("启动文档导入工作流失败：task_id=%s", task_id)
            raise RuntimeError(_UNAVAILABLE) from None

    async def start_from_summary(self, proposal_id: UUID) -> DocumentImportTaskResponse:
        """仅由用户的显式请求启动，并将草稿绑定到原总结消息。"""
        with SessionLocal() as guard:
            self._guard_session(guard)
            with SessionLocal() as db:
                proposal = get_summary_proposal(db, self.user_id, self.session_id, proposal_id, lock=True)
                if proposal is None:
                    raise NotFoundError("会话总结提议不存在")
                task = db.scalar(select(DocumentImportTask).where(DocumentImportTask.summary_proposal_id == proposal.id))
                existing = task is not None
                if task is not None and (task.draft_revision is not None or task.status == ImportSourceStatus.CANCELLED):
                    return self._task_response(task)
                if task is None:
                    task = DocumentImportTask(
                        id=uuid4(), session_id=self.session_id, source_message_id=proposal.request_message_id,
                        summary_proposal_id=proposal.id, display_message_id=proposal.summary_message_id,
                        status=ImportSourceStatus.PARSING.value,
                    )
                    db.add(task)
                task_id = task.id
                if guard.get_bind().dialect.name == "postgresql" and not guard.scalar(
                    select(func.pg_try_advisory_xact_lock(_task_lock_key(task_id)))
                ):
                    raise ConflictError("知识草稿正在生成，请稍后重试")
                if existing:
                    db.refresh(task)
                    if task.draft_revision is not None or task.status == ImportSourceStatus.CANCELLED:
                        return self._task_response(task)
                task.status = ImportSourceStatus.PARSING.value
                task.error_code = task.error_message = None
                request = self._workflow_input(task, ImportSourceType.CONVERSATION)
                db.commit()

            config = self._workflow_config(task_id)
            try:
                if existing:
                    # 生成失败或者进程中断后，从冻结的提议重跑原任务。
                    await self.graph.checkpointer.adelete_thread(config["configurable"]["thread_id"])
                result = await self.graph.ainvoke({"input": request}, config=config)
                response = await self.get(task_id)
                if response.status == ImportSourceStatus.FAILED or (
                    response.status == ImportSourceStatus.AWAITING_REVIEW and result.get("__interrupt__")
                ):
                    return response
                raise RuntimeError("会话导入工作流未返回预期结果")
            except (Exception, CancelledError) as exc:
                self._mark_failed(task_id, ImportSourceStatus.PARSING)
                if isinstance(exc, CancelledError):
                    raise
                logger.error("启动会话导入工作流失败：任务=%s，异常类型=%s", task_id, type(exc).__name__)
                response = await self.get(task_id)
                if response.draft is not None or response.status == ImportSourceStatus.FAILED:
                    return response
                raise RuntimeError("会话草稿暂时无法生成，请稍后重试") from None

    async def get(self, task_id: UUID) -> DocumentImportTaskResponse:
        with SessionLocal() as db:
            return self._task_response(self._load_task(db, task_id))

    async def read_source(self, task_id: UUID) -> tuple[str, ImportSourceType, bytes]:
        with SessionLocal() as db:
            task = self._load_task(db, task_id)
            attachment = self._task_attachment(db, task)
            if attachment is None or attachment.get("purged"):
                raise NotFoundError("笔记原件不可用")
            kind = attachment_source_type(attachment)
            size = attachment.get("size")
            if kind is None or not isinstance(size, int) or not 0 < size <= upload_limit():
                raise NotFoundError("笔记原件不可用")
            knowledge = KnowledgeService(db, self.user_id)
        try:
            content = await knowledge.storage.read(attachment["object_key"], max_bytes=size + 1)
        except FileNotFoundError as exc:
            raise NotFoundError("笔记原件不可用") from exc
        if len(content) != size or knowledge._calculate_hash(content) != attachment.get("content_hash"):
            raise OSError("笔记原件与上传记录不一致")
        return attachment["filename"], kind, content

    async def edit(
        self, task_id: UUID, revision: int, markdown: str | None = None, *, items: list[ImportItemEdit] | None = None,
    ) -> DocumentImportTaskResponse:
        if markdown is not None and not markdown.strip():
            raise ConflictError("草稿内容不能为空")
        return await self._resume(task_id, ImportFeedback(action="edit", revision=revision, markdown=markdown, items=items))

    async def confirm(self, task_id: UUID, revision: int) -> DocumentImportTaskResponse:
        response = await self._resume(task_id, ImportFeedback(action="confirm", revision=revision))
        if response.status == ImportSourceStatus.COMPLETED:
            await self._cleanup_terminal(task_id)
        return response

    async def cancel(self, task_id: UUID) -> DocumentImportTaskResponse:
        response = await self._resume(task_id, ImportFeedback(action="cancel"))
        if response.status in (ImportSourceStatus.COMPLETED, ImportSourceStatus.CANCELLED):
            await self._cleanup_terminal(task_id)
        return response

    async def retry(self, task_id: UUID) -> DocumentImportTaskResponse:
        return await self._resume(task_id, ImportFeedback(action="retry"))

    async def _resume(self, task_id: UUID, feedback: ImportFeedback) -> DocumentImportTaskResponse:
        with SessionLocal() as db:
            self._guard_session(db)
            task = self._load_task(db, task_id)
            if db.get_bind().dialect.name == "postgresql":
                # 同一检查点一次只允许一个操作跨进程恢复。锁随事务结束自动释放。
                lock_key = _task_lock_key(task_id)
                if not db.scalar(select(func.pg_try_advisory_xact_lock(lock_key))):
                    raise ConflictError("导入任务正在处理，请稍后重试")
                db.refresh(task)

            if feedback.action == "confirm" and task.status == ImportSourceStatus.COMPLETED:
                if feedback.revision != task.confirmed_revision:
                    raise ConflictError("草稿版本已变化，请刷新后再确认")
                return self._task_response(task)
            if feedback.action == "cancel" and task.status in (ImportSourceStatus.CANCELLED, ImportSourceStatus.COMPLETED):
                return self._task_response(task)

            # 在恢复检查点前拒绝无效操作,避免workerflow开始流转后发现异常造成资源浪费。（DocumentImportTask + graph checkpoint双重状态管理）
            if feedback.action == "retry":
                if task.status != ImportSourceStatus.FAILED or task.draft_revision is not None:
                    raise ConflictError("当前任务状态不允许重新解析")
                if task.summary_proposal_id is not None:
                    raise ConflictError("请从原会话总结重新生成知识草稿")
                attachment = self._task_attachment(db, task)
                if attachment is None or attachment.get("purged"):
                    raise ConflictError("原件已不可用于重试，请重新上传")
                latest_id = db.scalar(select(DocumentImportTask.id).where(
                    DocumentImportTask.source_message_id == task.source_message_id,
                    DocumentImportTask.source_attachment_id == task.source_attachment_id,
                ).order_by(DocumentImportTask.created_at.desc(), DocumentImportTask.id.desc()).limit(1))
                if latest_id != task.id:
                    raise ConflictError("此任务已有较新的导入记录，请操作较新的任务")
            elif feedback.action in ("edit", "confirm"):
                action_label = "编辑" if feedback.action == "edit" else "确认"
                # 兼容旧流程在单独提交「入库中」状态后中断的任务。
                can_resume_import = feedback.action == "confirm" and task.status == ImportSourceStatus.IMPORTING
                if (task.status not in _REVIEW_STATUSES and not can_resume_import) or task.draft_revision is None:
                    raise ConflictError(f"当前任务状态不允许{action_label}")
                if feedback.revision != task.draft_revision:
                    raise ConflictError(f"草稿版本已变化，请刷新后再{action_label}")
            elif task.status not in _REVIEW_STATUSES:
                raise ConflictError("当前任务状态不允许取消")

            if feedback.action == "edit" and (task.review_items is None) != (feedback.items is None):
                raise ConflictError("草稿编辑方式已变化，请刷新后再编辑")

            config = self._workflow_config(task_id)
            try:
                snapshot = await self.graph.aget_state(config)
                if snapshot.next != ("review",) or not snapshot.interrupts:
                    # 迁移来的草稿或异常中断的任务，从数据库重建审核暂停点。
                    attachment = self._task_attachment(db, task)
                    kind = attachment_source_type(attachment) if attachment is not None else None
                    result = await self.graph.ainvoke(
                        {"input": self._workflow_input(task, kind), "resume_existing": True}, config=config,
                    )
                    if not result.get("__interrupt__"):
                        raise RuntimeError("导入工作流无法恢复审核节点")
                await self.graph.ainvoke(Command(resume=feedback.model_dump(exclude_none=True)), config=config)
                db.refresh(task)
                if feedback.action == "confirm" and task.status == ImportSourceStatus.FAILED and task.error_code == ConflictError.code:
                    raise ConflictError(task.error_message or "草稿格式不符合入库要求")
                return self._task_response(task)
            except KnowAgentError:
                raise
            except (Exception, CancelledError) as exc:
                if feedback.action == "retry":
                    self._mark_failed(task_id, ImportSourceStatus.PARSING)
                elif feedback.action == "confirm":
                    self._mark_failed(task_id, ImportSourceStatus.IMPORTING)
                if isinstance(exc, CancelledError):
                    raise
                logger.exception("恢复文档导入工作流失败：task_id=%s action=%s", task_id, feedback.action)
                raise RuntimeError(_UNAVAILABLE) from None

    def _load_task(self, db, task_id: UUID) -> DocumentImportTask:
        task = db.execute(
            select(DocumentImportTask)
            .join(AgentSession, AgentSession.id == DocumentImportTask.session_id)
            .where(
                DocumentImportTask.id == task_id,
                DocumentImportTask.session_id == self.session_id,
                AgentSession.user_id == self.user_id,
            )
        ).scalar_one_or_none()
        if task is None:
            raise NotFoundError("导入任务不存在")
        return task

    @staticmethod
    def _task_attachment(db, task: DocumentImportTask) -> dict | None:
        if task.source_attachment_id is None:
            return None
        message = db.get(AgentMessage, task.source_message_id)
        if message is None:
            return None
        return next((item for item in (message.attachments or [])
                     if item.get("attachment_id") == str(task.source_attachment_id)), None)

    @staticmethod
    def _unavailable_source(message_id: UUID, error: str) -> dict:
        return {"task_id": None, "source_message_id": message_id, "status": "failed", "draft": None, "error": error}

    async def _cleanup_terminal(self, task_id: UUID) -> None:
        try:
            await self.graph.checkpointer.adelete_thread(self._workflow_config(task_id)["configurable"]["thread_id"])
        except Exception as exc:
            # 已提交的终态保持有效，会话删除时再次清理检查点。
            logger.warning("清理导入检查点失败：任务=%s，异常类型=%s", task_id, type(exc).__name__)

    def _workflow_input(self, task: DocumentImportTask, kind: ImportSourceType | None) -> dict:
        return KnowledgeImportInput(
            user_id=self.user_id,
            session_id=self.session_id,
            source_message_id=task.source_message_id,
            source_type=ImportSourceType.CONVERSATION if task.summary_proposal_id else (kind or ImportSourceType.MARKDOWN),
            summary_proposal_id=task.summary_proposal_id,
            source_attachment_id=task.source_attachment_id,
            task_id=task.id,
        ).model_dump(mode="json")

    @staticmethod
    def _workflow_config(task_id: UUID) -> dict:
        return {"configurable": {"thread_id": f"knowledge-import:{task_id}"}}

    @staticmethod
    def _task_response(task: DocumentImportTask) -> DocumentImportTaskResponse:
        draft = None
        if task.draft_markdown is not None:
            draft = MessageDraft(
                task_id=task.id,
                markdown=task.draft_markdown,
                revision=task.draft_revision,
                status=task.status,
                error=task.error_message,
                confirmed_revision=task.confirmed_revision,
                review_items=task.review_items,
            )
        return DocumentImportTaskResponse(
            task_id=task.id,
            source_message_id=task.source_message_id,
            status=task.status,
            draft=draft,
            error=task.error_message,
        )

    @staticmethod
    def _start_result(response: DocumentImportTaskResponse) -> dict:
        # 保留 Agent 工具消费的草稿字段。
        draft = response.draft
        return {
            "task_id": response.task_id,
            "source_message_id": response.source_message_id,
            "status": response.status,
            "draft": {"markdown": draft.markdown, "revision": draft.revision, "status": draft.status} if draft else None,
            "error": response.error,
        }

    @staticmethod
    def _mark_failed(task_id: UUID, expected_status: ImportSourceStatus) -> None:
        try:
            with SessionLocal() as db:
                task = db.get(DocumentImportTask, task_id, with_for_update=True)
                if task is not None and task.status == expected_status:
                    task.status = ImportSourceStatus.FAILED.value
                    task.error_message = _UNAVAILABLE
                    db.commit()
        except Exception:
            logger.exception("保存文档导入失败状态失败：task_id=%s", task_id)

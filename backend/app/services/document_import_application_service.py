"""调度独立知识导入工作流。"""

import logging
from asyncio import CancelledError
from pathlib import Path
from uuid import UUID, uuid4

from langgraph.types import Command
from sqlalchemy import func, select

from app.agent.context import ATTACHMENT_INLINE_LIMIT
from app.database import SessionLocal
from app.exceptions import ConflictError, KnowAgentError, NotFoundError
from app.models.agent import AgentMessage, AgentSession, DocumentImportTask
from app.schemas.chat import DocumentImportTaskResponse, MessageDraft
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


class DocumentImportApplicationService:
    """以当前用户和会话的身份启动或恢复单文档导入。"""

    def __init__(self, graph, user_id: UUID, session_id: UUID):
        if graph.checkpointer is None:
            raise ValueError("文档导入工作流需要配置检查点")
        self.graph = graph
        self.user_id = user_id
        self.session_id = session_id

    @staticmethod
    def list_attachments(user_id: UUID, session_id: UUID, filename: str | None = None) -> dict:
        """列出会话里的 Markdown 附件元数据，供模型选择导入来源。"""
        keyword = (filename or "").strip().casefold()
        stmt = (
            select(AgentMessage.id, AgentMessage.created_at, AgentMessage.attachments)
            .join(AgentSession, AgentSession.id == AgentMessage.session_id)
            .where(
                AgentMessage.session_id == session_id,
                AgentMessage.role == "user",
                AgentSession.user_id == user_id,
                AgentMessage.attachments != [],
            )
            .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
            .execution_options(yield_per=50)
        )
        items = []
        with SessionLocal() as db:
            for message_id, created_at, attachments in db.execute(stmt):
                if len(attachments) != 1:
                    continue
                attachment = attachments[0]
                name = attachment.get("filename", "")
                if attachment.get("source_type") != "markdown" or Path(name).suffix.lower() not in {".md", ".markdown"}:
                    continue
                if keyword and keyword not in name.casefold():
                    continue
                size = attachment.get("size")
                items.append({
                    "source_message_id": str(message_id),
                    "filename": name,
                    "size": size,
                    "created_at": created_at.isoformat(),
                    "can_import": isinstance(size, int) and 0 < size < ATTACHMENT_INLINE_LIMIT,
                })
                if len(items) == 21:
                    break
        return {"items": items[:20], "has_more": len(items) > 20}

    async def start(self, source_message_id: UUID) -> dict:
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
                if len(attachments) != 1:
                    return {
                        "task_id": None, "source_message_id": source_message_id,
                        "status": "failed", "draft": None, "error": "附件消息不存在或附件不可用",
                    }
                attachment_id = UUID(attachments[0]["attachment_id"])
                existing_task = db.scalars(
                    select(DocumentImportTask)
                    .where(
                        DocumentImportTask.session_id == self.session_id,
                        DocumentImportTask.source_message_id == source_message_id,
                        DocumentImportTask.source_attachment_id == attachment_id,
                        DocumentImportTask.status.in_(_ACTIVE_STATUSES),
                    )
                    .order_by(DocumentImportTask.created_at.desc(), DocumentImportTask.id.desc())
                    .limit(1)
                ).first()
                if existing_task is not None:
                    return self._start_result(self._task_response(existing_task))

                task = DocumentImportTask(
                    id=task_id,
                    session_id=self.session_id,
                    source_message_id=source_message_id,
                    source_attachment_id=attachment_id,
                    status=ImportSourceStatus.PARSING.value,
                )
                db.add(task)
                request = self._workflow_input(task)
                db.commit()

            result = await self.graph.ainvoke({"input": request}, config=self._workflow_config(task_id))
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

    async def get(self, task_id: UUID) -> DocumentImportTaskResponse:
        with SessionLocal() as db:
            return self._task_response(self._load_task(db, task_id))

    async def edit(self, task_id: UUID, revision: int, markdown: str) -> DocumentImportTaskResponse:
        if not markdown.strip():
            raise ConflictError("草稿内容不能为空")
        return await self._resume(task_id, ImportFeedback(action="edit", revision=revision, markdown=markdown))

    async def confirm(self, task_id: UUID, revision: int) -> DocumentImportTaskResponse:
        return await self._resume(task_id, ImportFeedback(action="confirm", revision=revision))

    async def cancel(self, task_id: UUID) -> DocumentImportTaskResponse:
        return await self._resume(task_id, ImportFeedback(action="cancel"))

    async def retry(self, task_id: UUID) -> DocumentImportTaskResponse:
        return await self._resume(task_id, ImportFeedback(action="retry"))

    async def _resume(self, task_id: UUID, feedback: ImportFeedback) -> DocumentImportTaskResponse:
        with SessionLocal() as db:
            task = self._load_task(db, task_id)
            if db.get_bind().dialect.name == "postgresql":
                # 同一检查点一次只允许一个操作跨进程恢复。锁随事务结束自动释放。
                lock_key = int.from_bytes(task_id.bytes[:8], byteorder="big", signed=True)
                if not db.scalar(select(func.pg_try_advisory_xact_lock(lock_key))):
                    raise ConflictError("导入任务正在处理，请稍后重试")
                db.refresh(task)

            if feedback.action == "confirm" and task.status == ImportSourceStatus.COMPLETED:
                if feedback.revision != task.confirmed_revision:
                    raise ConflictError("草稿版本已变化，请刷新后再确认")
                return self._task_response(task)
            if feedback.action == "cancel" and task.status in (ImportSourceStatus.CANCELLED, ImportSourceStatus.COMPLETED):
                return self._task_response(task)

            # 在恢复检查点前拒绝无效操作。子图仍会在写库时校验状态和版本。
            if feedback.action == "retry":
                if task.status != ImportSourceStatus.FAILED or task.draft_revision is not None:
                    raise ConflictError("当前任务状态不允许重新解析")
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

            config = self._workflow_config(task_id)
            try:
                snapshot = await self.graph.aget_state(config)
                if snapshot.next != ("review",) or not snapshot.interrupts:
                    # 迁移来的草稿或异常中断的任务，从数据库重建审核暂停点。
                    result = await self.graph.ainvoke(
                        {"input": self._workflow_input(task), "resume_existing": True}, config=config,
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

    def _workflow_input(self, task: DocumentImportTask) -> dict:
        return KnowledgeImportInput(
            user_id=self.user_id,
            session_id=self.session_id,
            source_message_id=task.source_message_id,
            source_type=ImportSourceType.MARKDOWN,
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

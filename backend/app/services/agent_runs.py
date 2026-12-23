"""负责接收和执行聊天任务，以及独立于执行的实时订阅。"""

import asyncio
import logging
import time
from collections import defaultdict
from contextlib import aclosing, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import delete, select, text

from app.agent.context import ATTACHMENT_INLINE_LIMIT
from app.agent.service import compact_agent_context
from app.config.logging import agent_run_log
from app.crud.agent import acquire_agent_session_lock, acquire_agent_stream_lock, get_agent_message, get_agent_session, get_turn_messages
from app.database import SessionLocal, engine
from app.exceptions import ConflictError, ImageAttachmentError, NotFoundError, PdfAttachmentError
from app.exceptions.common import AgentSessionBusyError
from app.models.agent import AgentRun, AgentRunEvent, AgentSession, DocumentImportTask
from app.schemas.chat import AgentRunResponse, ChatRequest
from app.services.chat_image import image_data_url, read_session_image
from app.services.chat_pdf import ChatPdfFiles, PdfProviderError, ensure_session_pdf, validate_chat_pdf
from app.services.conversation_service import ConversationService, PreparedTurn
from app.services.document_parsing.attachment import source_type_for_filename
from app.workflows.knowledge_import.schemas.common import ImportSourceType

logger = logging.getLogger(__name__)
ACTIVE = ("queued", "running")
EVENT_RETENTION = timedelta(days=7)
_PROCESS_LOCK_KEY = 0x4B4E4F574147454E
TERMINAL = ("agent_completed", "agent_error")
PUBLIC_FIELDS = {
    "agent_started": ("message_id",),
    "tool_started": ("tool", "call_id"),
    "tool_completed": ("tool", "call_id", "ok"),
}


@contextmanager
def agent_process_guard():
    """进程内订阅要求同一个数据库仅由一个任务执行进程服务。"""
    if engine.dialect.name != "postgresql":
        yield
        return
    with engine.connect() as connection:
        if not connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": _PROCESS_LOCK_KEY}):
            raise RuntimeError("Agent 后台任务仅支持一个 FastAPI 进程，请检查启动配置")
        try:
            connection.commit()
            yield
        finally:
            try:
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": _PROCESS_LOCK_KEY})
                connection.commit()
            except Exception:
                connection.invalidate()
                raise


def run_response(run: AgentRun) -> AgentRunResponse:
    return AgentRunResponse(run_id=run.id, turn_id=run.turn_id, message_id=run.message_id,
                            is_compaction=run.is_compaction, status=run.status, last_seq=run.last_seq)


def find_run(db, user_id: UUID, *, run_id: UUID | None = None, session_id: UUID | None = None):
    stmt = select(AgentRun).join(AgentSession).where(AgentSession.user_id == user_id, AgentSession.deleting.is_(False))
    if run_id is not None:
        stmt = stmt.where(AgentRun.id == run_id)
    else:
        stmt = stmt.where(AgentRun.session_id == session_id).order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
    return db.scalars(stmt.limit(1)).first()


@dataclass(frozen=True)
class RunEvent:
    seq: int
    type: str
    payload: dict


def append_event(db, run: AgentRun, event: str, payload: dict) -> RunEvent:
    run.last_seq += 1
    db.add(AgentRunEvent(run_id=run.id, seq=run.last_seq, type=event, payload=payload))
    return RunEvent(run.last_seq, event, payload)


def finish(db, run: AgentRun, state: str, payload: dict) -> RunEvent:
    run.status = state
    run.finished_at = datetime.now(timezone.utc)
    return append_event(db, run, "agent_completed" if state == "succeeded" else "agent_error", payload)


class AgentRunManager:
    """单 Web 进程拥有执行任务，事件队列仅用于在线订阅。"""

    def __init__(self, graph, session_factory=SessionLocal, *, queue_size: int = 128):
        self.graph = graph
        self.session_factory = session_factory
        self.tasks: set[asyncio.Task] = set()
        self.subscribers: dict[UUID, set[asyncio.Queue]] = defaultdict(set)
        self.queue_size = queue_size
        self.closing = False
        self.last_prune: datetime | None = None

    def recover(self) -> None:
        # 单进程启动时，上一进程的模型调用不自动重放。
        with self.session_factory() as db:
            for run in db.scalars(select(AgentRun).where(AgentRun.status.in_(ACTIVE))):
                for task in db.scalars(select(DocumentImportTask).where(
                    DocumentImportTask.origin_run_id == run.id, DocumentImportTask.status == "parsing",
                )):
                    task.status = "failed"
                    task.error_message = "文档整理已中断，可以重新发起整理"
                finish(db, run, "interrupted", {"code": "AGENT_INTERRUPTED", "message": "执行已中断，可以发送新一轮消息"} | self._preserve_draft(db, run))
            db.commit()
        self.prune()

    def prune(self) -> None:
        now = datetime.now(timezone.utc)
        if self.last_prune is not None and now - self.last_prune < timedelta(hours=1):
            return
        with self.session_factory() as db:
            db.execute(delete(AgentRunEvent).where(AgentRunEvent.run_id.in_(
                select(AgentRun.id).where(AgentRun.finished_at < now - EVENT_RETENTION),
            )))
            db.commit()
        self.last_prune = now

    async def submit(self, service: ConversationService, body: ChatRequest, upload: tuple[str, bytes] | None) -> AgentRunResponse:
        if self.closing:
            raise ConflictError("服务正在关闭，请稍后重试")
        db = service.db
        staged = None
        accepted = False
        try:
            if not acquire_agent_session_lock(db, body.session_id, shared=True):
                raise ConflictError("会话正在删除，请稍后重试")
            if get_agent_session(db, body.session_id, service.user_id) is None:
                raise NotFoundError("Agent 会话不存在")
            if not acquire_agent_stream_lock(db, body.session_id):
                raise AgentSessionBusyError()
            compact = upload is None and body.message.strip() == "/compact"
            turns = get_turn_messages(db, body.session_id, body.turn_id)
            user = next((m for m in turns if m.role == "user"), None)
            assistant = next((m for m in turns if m.role == "assistant"), None)
            previous = db.scalars(select(AgentRun).where(
                AgentRun.session_id == body.session_id, AgentRun.turn_id == body.turn_id,
            ).order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).limit(1)).first()
            actual = (upload[0], len(upload[1]), service.knowledge._calculate_hash(upload[1])) if upload else None
            stored = service._attachment_fingerprint(user)
            pdf_retry = bool(body.retry_run_id and user is not None and stored and source_type_for_filename(stored[0]) == ImportSourceType.PDF)
            if body.retry_run_id and not pdf_retry:
                raise ConflictError("当前轮次没有可重试的 PDF")
            if (user is not None and (user.content != body.message or (actual != stored and not (pdf_retry and upload is None)))) or (
                previous is not None and previous.is_compaction != compact
            ) or (compact and user is not None):
                raise ConflictError("turn_id 已用于其他消息，不能复用")
            if previous is not None and not (pdf_retry and previous.id == body.retry_run_id and previous.status in ("failed", "interrupted")):
                return run_response(previous)
            if db.scalar(select(AgentRun.id).where(AgentRun.session_id == body.session_id, AgentRun.status.in_(ACTIVE)).limit(1)):
                raise AgentSessionBusyError()
            if user is not None and assistant is None and not pdf_retry:
                raise ConflictError("该轮消息尚未完成，请使用新的 turn_id 重试")
            if pdf_retry and assistant is None:
                latest = db.scalar(select(AgentRun.id).where(
                    AgentRun.session_id == body.session_id, AgentRun.created_at > previous.created_at,
                ).limit(1)) if previous else None
                if latest:
                    raise ConflictError("会话已开始新的对话轮次，请重新发送这份 PDF")
            if user is None and not compact:
                if upload:
                    filename, content = upload
                    if source_type_for_filename(filename) == ImportSourceType.PDF:
                        await asyncio.to_thread(validate_chat_pdf, content)
                    staged = await service.stage_attachment(body.session_id, filename, content)
                prepared = service.prepare_turn(body.session_id, body.turn_id, body.message, staged, commit=False)
                message_id = prepared.message_id
            else:
                message_id = user.id if user else None
            run = AgentRun(id=uuid4(), session_id=body.session_id, turn_id=body.turn_id, message_id=message_id,
                           is_compaction=compact, retry_pdf=pdf_retry, status="queued", last_seq=0)
            db.add(run)
            terminal = finish(db, run, "succeeded", {"message_id": str(assistant.id)}) if assistant else None
            response = run_response(run)
            db.commit()
            accepted = True
            if terminal is None:
                task = asyncio.create_task(self.execute(response.run_id, service.user_id))
                self.tasks.add(task)
                task.add_done_callback(self.tasks.discard)
            return response
        finally:
            if not accepted:
                db.rollback()
                if staged is not None:
                    try:
                        await service.discard_attachment(staged)
                    except OSError:
                        logger.exception("未绑定的聊天附件清理失败")

    async def close(self) -> None:
        self.closing = True
        if self.tasks:
            _, pending = await asyncio.wait(self.tasks, timeout=10)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    def publish(self, run_id: UUID, event: RunEvent) -> None:
        for queue in tuple(self.subscribers.get(run_id, ())):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                self.disconnect(queue)

    @staticmethod
    def disconnect(queue: asyncio.Queue) -> None:
        while not queue.empty():
            queue.get_nowait()
        queue.put_nowait(None)

    def close_subscribers(self, run_id: UUID) -> None:
        for queue in tuple(self.subscribers.get(run_id, ())):
            self.disconnect(queue)

    async def subscribe(self, run_id: UUID, after_seq: int, *, finished: bool = False):
        queue = asyncio.Queue(self.queue_size)
        self.subscribers[run_id].add(queue)
        try:
            with self.session_factory() as db:
                history = [RunEvent(row.seq, row.type, row.payload) for row in db.scalars(
                    select(AgentRunEvent).where(AgentRunEvent.run_id == run_id, AgentRunEvent.seq > after_seq)
                    .order_by(AgentRunEvent.seq),
                )]
            for event in history:
                if event.seq != after_seq + 1:
                    return
                yield event
                after_seq = event.seq
                if event.type in TERMINAL:
                    return
            if finished:
                return
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                except TimeoutError:
                    yield None  # 仅发送心跳，不访问数据库。
                    continue
                if event is None or event.seq > after_seq + 1:
                    return
                if event.seq <= after_seq:
                    continue
                yield event
                after_seq = event.seq
                if event.type in TERMINAL:
                    return
        finally:
            self.subscribers[run_id].discard(queue)
            if not self.subscribers[run_id]:
                del self.subscribers[run_id]

    async def _prepare(self, db, run: AgentRun, service: ConversationService) -> PreparedTurn:
        message = get_agent_message(db, run.session_id, run.message_id)
        if message is None or message.role != "user":
            raise RuntimeError("任务对应的用户消息不存在")
        attachment = service._attachment_from_message(message)
        if attachment:
            if attachment.source_type == ImportSourceType.PDF:
                _, file_id = await ensure_session_pdf(db, service.knowledge.storage, ChatPdfFiles(), service.user_id, run.session_id, message.id)
                attachment = replace(attachment, model_pdf_id=file_id)
            elif attachment.source_type == ImportSourceType.IMAGE:
                _, mime, content = await read_session_image(db, service.knowledge.storage, service.user_id, run.session_id, message.id)
                attachment = replace(attachment, model_image_url=image_data_url(mime, content))
            elif attachment.size < ATTACHMENT_INLINE_LIMIT:
                content = await service.knowledge.storage.read(attachment.object_key, max_bytes=ATTACHMENT_INLINE_LIMIT)
                if len(content) != attachment.size or service.knowledge._calculate_hash(content) != attachment.content_hash:
                    raise OSError("Markdown 原件与上传记录不一致")
                attachment = replace(attachment, model_text=content.decode("utf-8-sig"))
        return PreparedTurn(run.session_id, run.turn_id, message.content, attachment, message_id=message.id, retry_pdf=run.retry_pdf)

    def _event(self, run_id: UUID, event_type: str, payload: dict, *, state: str | None = None) -> bool:
        with self.session_factory() as db:
            run = db.get(AgentRun, run_id, with_for_update=True)
            if run is None or run.status not in ACTIVE:
                return False
            if state in ("failed", "interrupted"):
                payload = payload | self._preserve_draft(db, run)
            event = finish(db, run, state, payload) if state else append_event(db, run, event_type, payload)
            db.commit()
        self.publish(run_id, event)
        if state is not None:
            self._log_terminal(state, payload.get("code"))
        return True

    @staticmethod
    def _preserve_draft(db, run: AgentRun) -> dict:
        task = db.scalar(select(DocumentImportTask).where(
            DocumentImportTask.origin_run_id == run.id,
            DocumentImportTask.display_message_id.is_(None),
            DocumentImportTask.draft_markdown.is_not(None),
        ).order_by(DocumentImportTask.created_at.desc(), DocumentImportTask.id.desc()).limit(1))
        if task is None:
            return {}
        # 回复未保存时，草稿仍可跟随本轮用户消息从历史中恢复。
        task.display_message_id = run.message_id
        return {"draft_task_id": str(task.id)}

    async def execute(self, run_id: UUID, user_id: UUID) -> None:
        log_token = agent_run_log.set((str(run_id), time.perf_counter()))
        try:
            with self.session_factory() as db:
                run = db.get(AgentRun, run_id, with_for_update=True)
                if run is None or run.status != "queued":
                    return
                run.status = "running"
                db.commit()
                logger.info("Agent 开始执行", extra={"event": "agent.started", "state": "running"})
                service = ConversationService(db, user_id)
                if run.is_compaction:
                    session_id = run.session_id
                    db.rollback()
                    event = await compact_agent_context(self.graph, user_id, session_id)
                    await self._terminal(run_id, event)
                else:
                    prepared = await self._prepare(db, run, service)
                    db.rollback()  # 不让读取附件的事务持续到模型结束。
                    await self._consume(run_id, service, prepared)
        except asyncio.CancelledError:
            await self._fail(run_id, "interrupted", "AGENT_INTERRUPTED", "执行已中断，可以发送新一轮消息")
            raise
        except (ImageAttachmentError, PdfAttachmentError) as exc:
            await self._fail(run_id, "failed", exc.code, exc.message)
        except PdfProviderError:
            logger.exception("Agent PDF 请求失败", extra={"hide_exception_message": True})
            await self._fail(run_id, "failed", "AGENT_PDF_UNAVAILABLE", "PDF 暂时无法处理，请稍后重试")
        except Exception:
            logger.exception("Agent 后台任务执行失败：任务=%s", run_id)
            await self._fail(run_id, "failed", "AGENT_ERROR", "Agent 执行失败，请稍后重试")
        finally:
            try:
                self.prune()
            except Exception:
                logger.exception("清理 Agent 事件历史失败")
            finally:
                agent_run_log.reset(log_token)

    @staticmethod
    def _log_terminal(state: str, code: str | None = None) -> None:
        run = agent_run_log.get()
        if run is None:
            return
        duration = int((time.perf_counter() - run[1]) * 1000)
        label = {"succeeded": "完成", "failed": "失败", "interrupted": "中断"}[state]
        extra = {"event": "agent.finished", "state": state, "duration_ms": duration}
        if code is not None:
            extra["error_code"] = code
        logger.log(logging.INFO if state == "succeeded" else logging.WARNING,
                   "Agent 执行%s %dms%s", label, duration, f" 代码={code}" if code else "", extra=extra)

    async def _fail(self, run_id: UUID, state: str, code: str, message: str) -> None:
        # 仅重试终态持久化，不重新执行图或工具。
        delay = 0.1
        while True:
            try:
                if self._event(run_id, "agent_error", {"code": code, "message": message}, state=state):
                    return
                # 提交结果未知时，可能已写入终态。让订阅重连查询实际结果。
                break
            except Exception:
                logger.exception("保存 Agent 任务终态失败：任务=%s", run_id)
                if self.closing:
                    break
            await asyncio.sleep(delay)
            delay = min(delay * 2, 15)
        self.close_subscribers(run_id)

    async def _terminal(self, run_id: UUID, event: dict) -> None:
        if event["type"] == "agent_completed":
            self._event(run_id, "agent_completed", {"final_response": event["final_response"]}, state="succeeded")
        else:
            code = str(event.get("code", "AGENT_ERROR"))
            message = {
                "MESSAGE_PERSISTENCE_ERROR": "回答保存失败，请稍后重试",
                "AGENT_CONTEXT_COMPACTION_FAILED": "上下文压缩失败，请稍后重试",
            }.get(code, str(event.get("message", "Agent 执行失败，请稍后重试")))
            await self._fail(run_id, "failed", code, message)

    async def _consume(self, run_id: UUID, service: ConversationService, prepared: PreparedTurn) -> None:
        committed: list[RunEvent] = []
        chunks: list[str] = []
        size = 0
        timer: asyncio.TimerHandle | None = None
        flush_error: Exception | None = None

        def take_chunks() -> str:
            nonlocal size, timer
            if timer:
                timer.cancel()
                timer = None
            text = "".join(chunks)
            chunks.clear()
            size = 0
            return text

        def flush() -> None:
            nonlocal flush_error
            if text := take_chunks():
                try:
                    self._event(run_id, "message_delta", {"content": text})
                except Exception as exc:
                    logger.exception("保存 Agent 文本片段失败：任务=%s", run_id)
                    flush_error = exc

        def save_completed(db, payload):
            if flush_error is not None:
                raise flush_error
            run = db.get(AgentRun, run_id, with_for_update=True)
            if text := take_chunks():
                committed.append(append_event(db, run, "message_delta", {"content": text}))
            committed.append(finish(db, run, "succeeded", payload))

        try:
            async with aclosing(service._stream_turn(self.graph, prepared, save_completed=save_completed, run_id=run_id)) as events:
                async for event in events:
                    kind = event["type"]
                    if kind == "message_delta":
                        chunks.append(event["content"])
                        size += len(event["content"])
                        if timer is None:
                            timer = asyncio.get_running_loop().call_later(0.08, flush)
                        if size >= 256:
                            flush()
                        continue
                    flush()
                    if kind == "agent_completed" and committed:
                        for saved in committed:
                            self.publish(run_id, saved)
                        self._log_terminal("succeeded")
                        return
                    if kind == "agent_error":
                        await self._terminal(run_id, event)
                        return
                    if flush_error is not None:
                        raise flush_error
                    if kind in PUBLIC_FIELDS:
                        payload = {key: event[key] for key in PUBLIC_FIELDS[kind] if event.get(key) is not None}
                        if self._event(run_id, kind, payload) and kind in {"tool_started", "tool_completed"}:
                            label = "开始" if kind == "tool_started" else ("完成" if payload.get("ok") else "失败")
                            logger.info("工具%s：%s", label, payload.get("tool", "未知工具"), extra={
                                "event": f"agent.{kind}", **payload,
                            })
            raise RuntimeError("Agent 事件流未生成终态")
        finally:
            if timer:
                timer.cancel()

"""聊天附件的隔离存储与知识导入任务。"""
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.crud.agent import get_agent_session
from app.exceptions import NotFoundError, ConflictError
from app.models.agent_attachment import AgentAttachment
from app.models.knowledge import KnowledgeSource
from sqlalchemy.exc import IntegrityError
from app.services.knowledge_service import KnowledgeService


class AgentAttachmentService:
    def __init__(self, db: Session, user_id: UUID, session_id: UUID):
        self.db = db
        self.user_id = user_id
        self.session_id = session_id
        self.knowledge = KnowledgeService(db, user_id)

    def _assert_session(self):
        if get_agent_session(self.db, self.session_id, self.user_id) is None:
            raise NotFoundError("Agent 会话不存在")

    async def upload(self, filename: str, content: bytes) -> AgentAttachment:
        self._assert_session()
        self.knowledge._validate_filename(filename)
        self.knowledge._validate_size(content)
        self.knowledge._validate_encoding(content)
        digest = self.knowledge._calculate_hash(content)
        attachment_id = uuid4()
        key = f"users/{self.user_id}/agent-attachments/{self.session_id}/{attachment_id}.md"
        await self.knowledge.storage.save(key, content)
        attachment = AgentAttachment(id=attachment_id, session_id=self.session_id, filename=filename,
                                     object_key=key, content_hash=digest)
        try:
            self.db.add(attachment)
            self.db.commit()
            self.db.refresh(attachment)
        except Exception:
            self.db.rollback()
            await self.knowledge.storage.delete(key)
            raise
        return attachment

    def get(self, attachment_id: UUID) -> AgentAttachment:
        self._assert_session()
        attachment = self.db.execute(select(AgentAttachment).where(
            AgentAttachment.id == attachment_id, AgentAttachment.session_id == self.session_id,
        )).scalar_one_or_none()
        if attachment is None:
            raise NotFoundError("聊天附件不存在")
        return attachment

    def list(self) -> list[AgentAttachment]:
        self._assert_session()
        return list(self.db.execute(select(AgentAttachment).where(
            AgentAttachment.session_id == self.session_id,
        ).order_by(AgentAttachment.created_at, AgentAttachment.id)).scalars())

    def start_import(self, attachment_id: UUID) -> KnowledgeSource:
        self._assert_session()
        attachment = self.db.execute(select(AgentAttachment).where(
            AgentAttachment.id == attachment_id,
            AgentAttachment.session_id == self.session_id,
        ).with_for_update()).scalar_one_or_none()
        if attachment is None:
            raise NotFoundError("聊天附件不存在")
        if attachment.source_id:
            source = self.db.execute(select(KnowledgeSource).where(
                KnowledgeSource.id == attachment.source_id,
                KnowledgeSource.user_id == self.user_id,
            )).scalar_one_or_none()
            if source is None:
                raise ConflictError("导入任务状态无效")
            return source
        path = self.knowledge.storage._path(attachment.object_key)
        if not path.is_file():
            raise FileNotFoundError("附件文件不存在")
        source = KnowledgeSource(id=uuid4(), user_id=self.user_id, name=attachment.filename,
            source_type="markdown", content_hash=attachment.content_hash,
            object_key=attachment.object_key, file_size=path.stat().st_size,
            parse_status="pending", retry_count=0)
        try:
            self.db.add(source)
            self.db.flush()
            attachment.source_id = source.id
            self.db.commit()
            self.db.refresh(source)
        except IntegrityError as exc:
            self.db.rollback()
            if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == "uq_source_user_hash":
                raise ConflictError("文件内容已存在，请查看已有知识来源") from exc
            raise
        return source

"""保存聊天附件与导入任务之间的归属关系。"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, ForeignKey, Index, String, TIMESTAMP, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class AgentAttachment(Base):
    __tablename__ = "agent_attachments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False)
    filename = Column(String(255), nullable=False)
    object_key = Column(String(500), nullable=False)
    content_hash = Column(String(64), nullable=False)
    source_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_sources.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        UniqueConstraint("session_id", "id", name="uq_agent_attachment_session_id"),
        Index("idx_agent_attachment_session_created", "session_id", "created_at", "id"),
    )

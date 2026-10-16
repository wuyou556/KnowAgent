from datetime import datetime, timezone
import uuid

from sqlalchemy import TIMESTAMP, UUID, Column, ForeignKey, Index, SmallInteger, String, Text

from app.database import Base


class KnowledgeEmbeddingTask(Base):
    """知识点向量化任务（知识点级队列）"""
    __tablename__ = "knowledge_embedding_tasks"

    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    knowledge_point_id = Column(
                                UUID(as_uuid=True),
                                ForeignKey("knowledge_points.id", ondelete="CASCADE"),
                                nullable=False,
                            )

    status      = Column(String(20), nullable=False, default="pending_embedding") # pending_embedding / embedding / completed / failed

    error       = Column(Text, nullable=True)

    retry_count = Column(SmallInteger, nullable=False, default=0)

    created_at   = Column(TIMESTAMP(timezone=True), nullable=False,
                          default=lambda: datetime.now(timezone.utc))
    started_at   = Column(TIMESTAMP(timezone=True), nullable=True)
    completed_at = Column(TIMESTAMP(timezone=True), nullable=True)

    __table_args__ = (
        Index("idx_embed_task_pending", "status", "created_at"),
    )

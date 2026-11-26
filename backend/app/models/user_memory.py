"""Single-user habit memories, with a short summary separate from full content."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Column, ForeignKey, Index, String, Text, TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class UserMemory(Base):
    """A user-confirmed habit memory; identity is implicit in single-user mode."""

    __tablename__ = "user_memories"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(30), nullable=False)
    summary = Column(Text, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        TIMESTAMP(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        CheckConstraint(
            "category IN ('explanation_preference', 'content_preference', 'interaction_preference', "
            "'learning_habit', 'agent_usage_preference')",
            name="ck_user_memory_category",
        ),
        CheckConstraint("length(btrim(summary)) > 0", name="ck_user_memory_summary_nonempty"),
        CheckConstraint("length(btrim(content)) > 0", name="ck_user_memory_content_nonempty"),
        Index("idx_user_memory_category_created", "category", "created_at", "id"),
    )

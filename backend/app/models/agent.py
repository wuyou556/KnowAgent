import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TIMESTAMP,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class AgentSession(Base):
    """用户可见的 Agent 会话资源。"""

    __tablename__ = "agent_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        TIMESTAMP(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class AgentMessage(Base):
    """保存用户可见的聊天消息、附件引用和可选的草稿卡片数据。"""

    __tablename__ = "agent_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False)
    turn_id = Column(UUID(as_uuid=True), nullable=False)
    role = Column(String(20), nullable=False)
    # 普通聊天文本；草稿正文单独保存，不应直接作为模型消息输入。
    content = Column(Text, nullable=False)

    # 用户消息的可选 Markdown 附件，文件路径由服务端生成。
    attachment_name = Column(String(255), nullable=True)
    attachment_size = Column(BigInteger, nullable=True)
    attachment_object_key = Column(String(500), nullable=True)
    attachment_content_hash = Column(String(64), nullable=True)

    # 助手消息的可选草稿卡片。
    draft_markdown = Column(Text, nullable=True)
    draft_revision = Column(Integer, nullable=True)
    draft_status = Column(String(32), nullable=True)
    draft_error = Column(Text, nullable=True)
    draft_confirmed_revision = Column(Integer, nullable=True)

    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        UniqueConstraint("session_id", "turn_id", "role", name="uq_agent_message_turn_role"),
        CheckConstraint("role IN ('user', 'assistant')", name="ck_agent_message_role"),
        CheckConstraint(
            """
            (
                attachment_name IS NULL
                AND attachment_size IS NULL
                AND attachment_object_key IS NULL
                AND attachment_content_hash IS NULL
            )
            OR
            (
                role = 'user'
                AND attachment_name IS NOT NULL
                AND length(trim(attachment_name)) > 0
                AND attachment_size IS NOT NULL
                AND attachment_size > 0
                AND attachment_object_key IS NOT NULL
                AND length(trim(attachment_object_key)) > 0
                AND attachment_content_hash IS NOT NULL
                AND length(attachment_content_hash) = 64
            )
            """,
            name="ck_agent_message_attachment_consistent",
        ),
        CheckConstraint(
            """
            (
                draft_markdown IS NULL
                AND draft_revision IS NULL
                AND draft_status IS NULL
                AND draft_error IS NULL
                AND draft_confirmed_revision IS NULL
            )
            OR
            (
                role = 'assistant'
                AND draft_markdown IS NOT NULL
                AND draft_revision IS NOT NULL
                AND draft_revision >= 1
                AND draft_status IS NOT NULL
                AND draft_status IN (
                    'awaiting_review',
                    'importing',
                    'completed',
                    'failed',
                    'cancelled'
                )
                AND (
                    draft_confirmed_revision IS NULL
                    OR (
                        draft_confirmed_revision >= 1
                        AND draft_confirmed_revision <= draft_revision
                    )
                )
            )
            """,
            name="ck_agent_message_draft_consistent",
        ),
        Index("idx_agent_message_session_created", "session_id", "created_at", "id"),
    )

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    TIMESTAMP,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.database import Base


class AgentSession(Base):
    """用户可见的 Agent 会话资源。"""

    __tablename__ = "agent_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=True)
    summary_cursor_id = Column(UUID(as_uuid=True), nullable=True)
    deleting = Column(Boolean, nullable=False, default=False, server_default=false())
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
    is_summary_turn = Column(Boolean, nullable=False, default=False, server_default=false())
    # 图文正文使用附件 ID 关联原图，文本列兼容历史消息及会话摘要。
    content_parts = Column(JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql"), nullable=True)

    # 附件路径只保存在服务端，响应中仅提供公开元数据。
    attachments = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list, server_default="[]")

    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        UniqueConstraint("session_id", "turn_id", "role", name="uq_agent_message_turn_role"),
        CheckConstraint("role IN ('user', 'assistant')", name="ck_agent_message_role"),
        CheckConstraint(
            "jsonb_typeof(attachments) = 'array' AND (role = 'user' OR jsonb_array_length(attachments) = 0)",
            name="ck_agent_message_attachments_array",
        ).ddl_if(dialect="postgresql"),
        Index("idx_agent_message_session_created", "session_id", "created_at", "id"),
    )


class ConversationSummaryProposal(Base):
    """总结时冻结的消息范围，供用户稍后生成同一批草稿。"""

    __tablename__ = "conversation_summary_proposals"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False)
    request_message_id = Column(UUID(as_uuid=True), ForeignKey("agent_messages.id", ondelete="CASCADE"), nullable=False)
    summary_message_id = Column(UUID(as_uuid=True), ForeignKey("agent_messages.id", ondelete="CASCADE"), nullable=False, unique=True)
    message_ids = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)


class DocumentImportTask(Base):
    """附件或会话总结的导入任务及其当前草稿。"""

    __tablename__ = "document_import_tasks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    source_message_id = Column(UUID(as_uuid=True), ForeignKey("agent_messages.id", ondelete="CASCADE"), nullable=False)
    source_attachment_id = Column(UUID(as_uuid=True), nullable=True)
    origin_run_id = Column(UUID(as_uuid=True), ForeignKey("agent_runs.id", ondelete="SET NULL"), nullable=True)
    origin_tool_call_id = Column(Text, nullable=True)
    summary_proposal_id = Column(UUID(as_uuid=True), ForeignKey("conversation_summary_proposals.id", ondelete="CASCADE"), nullable=True, unique=True)
    display_message_id = Column(UUID(as_uuid=True), ForeignKey("agent_messages.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String(32), nullable=False)
    draft_markdown = Column(Text, nullable=True)
    review_items = Column(JSON().with_variant(JSONB(none_as_null=True), "postgresql"), nullable=True)
    draft_revision = Column(Integer, nullable=True)
    confirmed_revision = Column(Integer, nullable=True)
    error_code = Column(String(64), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        CheckConstraint(
            "(source_attachment_id IS NULL) != (summary_proposal_id IS NULL)", name="ck_document_import_task_source",
        ),
        UniqueConstraint("origin_run_id", "origin_tool_call_id", name="uq_document_import_origin_call"),
        CheckConstraint("status IN ('parsing', 'awaiting_review', 'importing', 'completed', 'failed', 'cancelled')", name="ck_document_import_task_status"),
        CheckConstraint("(draft_markdown IS NULL AND draft_revision IS NULL) OR (draft_markdown IS NOT NULL AND draft_revision IS NOT NULL AND draft_revision >= 1)", name="ck_document_import_task_draft"),
        CheckConstraint("confirmed_revision IS NULL OR (draft_revision IS NOT NULL AND confirmed_revision >= 1 AND confirmed_revision <= draft_revision)", name="ck_document_import_task_confirmed_revision"),
    )


class AgentRun(Base):
    """一轮后台执行的状态；聊天内容仍由消息表保存。"""

    __tablename__ = "agent_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False)
    turn_id = Column(UUID(as_uuid=True), nullable=False)
    message_id = Column(UUID(as_uuid=True), ForeignKey("agent_messages.id", ondelete="CASCADE"), nullable=True)
    status = Column(String(20), nullable=False, default="queued")
    is_compaction = Column(Boolean, nullable=False, default=False)
    retry_pdf = Column(Boolean, nullable=False, default=False)
    last_seq = Column(Integer, nullable=False, default=0)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    finished_at = Column(TIMESTAMP(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed', 'interrupted')", name="ck_agent_run_status"),
        Index("ix_agent_runs_session_created", "session_id", "created_at", "id"),
        Index("uq_agent_runs_active_session", "session_id", unique=True,
              postgresql_where=text("status IN ('queued', 'running')"),
              sqlite_where=text("status IN ('queued', 'running')")),
    )


class AgentRunEvent(Base):
    """有序事件日志，只保留恢复订阅所需的信息。"""

    __tablename__ = "agent_run_events"

    run_id = Column(UUID(as_uuid=True), ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True)
    seq = Column(Integer, primary_key=True)
    type = Column(String(32), nullable=False)
    payload = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

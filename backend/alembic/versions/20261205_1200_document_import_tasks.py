"""将消息附件和草稿迁移到新的导入任务结构。"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "document_import_tasks_20261205"
down_revision = "remove_legacy_sources_20261201"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_messages", sa.Column("attachments", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.execute("""
        UPDATE agent_messages SET attachments = jsonb_build_array(jsonb_build_object(
            'attachment_id', gen_random_uuid()::text, 'filename', attachment_name,
            'source_type', 'markdown', 'size', attachment_size,
            'object_key', attachment_object_key, 'content_hash', attachment_content_hash
        )) WHERE attachment_object_key IS NOT NULL
    """)
    op.create_check_constraint("ck_agent_message_attachments_array", "agent_messages", "jsonb_typeof(attachments) = 'array' AND (role = 'user' OR jsonb_array_length(attachments) = 0)")
    op.create_table(
        "document_import_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_attachment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("display_message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_messages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("draft_markdown", sa.Text(), nullable=True),
        sa.Column("draft_revision", sa.Integer(), nullable=True),
        sa.Column("confirmed_revision", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('parsing', 'awaiting_review', 'importing', 'completed', 'failed', 'cancelled')", name="ck_document_import_task_status"),
        sa.CheckConstraint("(draft_markdown IS NULL AND draft_revision IS NULL) OR (draft_markdown IS NOT NULL AND draft_revision IS NOT NULL AND draft_revision >= 1)", name="ck_document_import_task_draft"),
        sa.CheckConstraint("confirmed_revision IS NULL OR (draft_revision IS NOT NULL AND confirmed_revision >= 1 AND confirmed_revision <= draft_revision)", name="ck_document_import_task_confirmed_revision"),
    )
    op.create_index("ix_document_import_tasks_session_id", "document_import_tasks", ["session_id"])
    op.create_index("ix_document_import_tasks_display_message_id", "document_import_tasks", ["display_message_id"])
    # 原流程只读取当前轮次的用户附件，无法匹配的旧草稿不迁移。
    op.execute("""
        INSERT INTO document_import_tasks
            (id, session_id, source_message_id, source_attachment_id, display_message_id,
             status, draft_markdown, draft_revision, confirmed_revision, error_message, created_at, updated_at)
        SELECT gen_random_uuid(), a.session_id, u.id, (u.attachments->0->>'attachment_id')::uuid, a.id,
               a.draft_status, a.draft_markdown, a.draft_revision, a.draft_confirmed_revision,
               a.draft_error, a.created_at, a.created_at
        FROM agent_messages a JOIN agent_messages u
          ON u.session_id = a.session_id AND u.turn_id = a.turn_id AND u.role = 'user'
        WHERE a.role = 'assistant' AND a.draft_markdown IS NOT NULL
          AND jsonb_array_length(u.attachments) = 1
    """)
    op.drop_constraint("ck_agent_message_attachment_consistent", "agent_messages", type_="check")
    op.drop_constraint("ck_agent_message_draft_consistent", "agent_messages", type_="check")
    for name in ("attachment_name", "attachment_size", "attachment_object_key", "attachment_content_hash", "draft_markdown", "draft_revision", "draft_status", "draft_error", "draft_confirmed_revision"):
        op.drop_column("agent_messages", name)


def downgrade() -> None:
    raise RuntimeError("导入任务迁移包含旧草稿清理，不支持自动降级")

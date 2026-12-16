"""保存会话总结范围，并允许同一提议生成一个导入任务。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "conversation_summary_20261216"
down_revision = "chat_image_content_20261213"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_sessions", sa.Column("summary_cursor_id", sa.Uuid(), nullable=True))
    op.add_column("agent_messages", sa.Column("is_summary_turn", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "conversation_summary_proposals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_message_id", sa.Uuid(), sa.ForeignKey("agent_messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("summary_message_id", sa.Uuid(), sa.ForeignKey("agent_messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message_ids", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint("summary_message_id"),
    )
    op.alter_column("document_import_tasks", "source_attachment_id", nullable=True)
    op.add_column("document_import_tasks", sa.Column("summary_proposal_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_import_task_summary_proposal", "document_import_tasks", "conversation_summary_proposals", ["summary_proposal_id"], ["id"], ondelete="CASCADE")
    op.create_unique_constraint("uq_import_task_summary_proposal", "document_import_tasks", ["summary_proposal_id"])
    op.create_check_constraint("ck_document_import_task_source", "document_import_tasks", "(source_attachment_id IS NULL) != (summary_proposal_id IS NULL)")


def downgrade() -> None:
    op.execute("DELETE FROM document_import_tasks WHERE summary_proposal_id IS NOT NULL")
    op.drop_constraint("ck_document_import_task_source", "document_import_tasks", type_="check")
    op.drop_constraint("uq_import_task_summary_proposal", "document_import_tasks", type_="unique")
    op.drop_constraint("fk_import_task_summary_proposal", "document_import_tasks", type_="foreignkey")
    op.drop_column("document_import_tasks", "summary_proposal_id")
    op.alter_column("document_import_tasks", "source_attachment_id", nullable=False)
    op.drop_table("conversation_summary_proposals")
    op.drop_column("agent_messages", "is_summary_turn")
    op.drop_column("agent_sessions", "summary_cursor_id")

"""持久化 Agent 运行状态和可回放事件。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "agent_runs_20261218"
down_revision = "conversation_summary_20261216"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("agent_messages.id", ondelete="CASCADE")),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("is_compaction", sa.Boolean(), nullable=False),
        sa.Column("retry_pdf", sa.Boolean(), nullable=False),
        sa.Column("last_seq", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("finished_at", sa.TIMESTAMP(timezone=True)),
        sa.CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed', 'interrupted')", name="ck_agent_run_status"),
    )
    op.create_index("ix_agent_runs_session_created", "agent_runs", ["session_id", "created_at", "id"])
    op.create_index("uq_agent_runs_active_session", "agent_runs", ["session_id"], unique=True,
                    postgresql_where=sa.text("status IN ('queued', 'running')"))
    op.create_table(
        "agent_run_events",
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("seq", sa.Integer(), primary_key=True),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )
    op.add_column("document_import_tasks", sa.Column("origin_run_id", sa.Uuid(), nullable=True))
    op.add_column("document_import_tasks", sa.Column("origin_tool_call_id", sa.Text(), nullable=True))
    op.create_foreign_key("fk_document_import_origin_run", "document_import_tasks", "agent_runs", ["origin_run_id"], ["id"], ondelete="SET NULL")
    op.create_unique_constraint("uq_document_import_origin_call", "document_import_tasks", ["origin_run_id", "origin_tool_call_id"])


def downgrade() -> None:
    op.drop_constraint("uq_document_import_origin_call", "document_import_tasks", type_="unique")
    op.drop_constraint("fk_document_import_origin_run", "document_import_tasks", type_="foreignkey")
    op.drop_column("document_import_tasks", "origin_tool_call_id")
    op.drop_column("document_import_tasks", "origin_run_id")
    op.drop_table("agent_run_events")
    op.drop_table("agent_runs")

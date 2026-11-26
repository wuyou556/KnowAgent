"""增加按会话归属的聊天附件记录。"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "agent_attachment_20261126"
down_revision = "user_ownership_20261126"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agent_attachments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("object_key", sa.String(500), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("knowledge_sources.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.UniqueConstraint("session_id", "id", name="uq_agent_attachment_session_id"),
    )
    op.create_index("idx_agent_attachment_session_created", "agent_attachments", ["session_id", "created_at", "id"])


def downgrade():
    op.drop_index("idx_agent_attachment_session_created", table_name="agent_attachments")
    op.drop_table("agent_attachments")

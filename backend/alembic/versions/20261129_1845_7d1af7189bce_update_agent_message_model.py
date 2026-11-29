"""为聊天消息增加附件与草稿卡片字段。"""
from alembic import op
import sqlalchemy as sa

# 迁移版本标识。
revision = "7d1af7189bce"
down_revision = "agent_attachment_20261126"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_messages", sa.Column("attachment_name", sa.String(length=255), nullable=True))
    op.add_column("agent_messages", sa.Column("attachment_size", sa.BigInteger(), nullable=True))
    op.add_column("agent_messages", sa.Column("attachment_object_key", sa.String(length=500), nullable=True))
    op.add_column("agent_messages", sa.Column("attachment_content_hash", sa.String(length=64), nullable=True))
    op.add_column("agent_messages", sa.Column("draft_markdown", sa.Text(), nullable=True))
    op.add_column("agent_messages", sa.Column("draft_revision", sa.Integer(), nullable=True))
    op.add_column("agent_messages", sa.Column("draft_status", sa.String(length=32), nullable=True))
    op.add_column("agent_messages", sa.Column("draft_error", sa.Text(), nullable=True))
    op.add_column("agent_messages", sa.Column("draft_confirmed_revision", sa.Integer(), nullable=True))

    op.create_check_constraint(
        "ck_agent_message_attachment_consistent",
        "agent_messages",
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
            AND length(btrim(attachment_name)) > 0
            AND attachment_size IS NOT NULL
            AND attachment_size > 0
            AND attachment_object_key IS NOT NULL
            AND length(btrim(attachment_object_key)) > 0
            AND attachment_content_hash IS NOT NULL
            AND length(attachment_content_hash) = 64
        )
        """,
    )
    op.create_check_constraint(
        "ck_agent_message_draft_consistent",
        "agent_messages",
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
    )


def downgrade() -> None:
    op.drop_constraint("ck_agent_message_draft_consistent", "agent_messages", type_="check")
    op.drop_constraint("ck_agent_message_attachment_consistent", "agent_messages", type_="check")
    op.drop_column("agent_messages", "draft_confirmed_revision")
    op.drop_column("agent_messages", "draft_error")
    op.drop_column("agent_messages", "draft_status")
    op.drop_column("agent_messages", "draft_revision")
    op.drop_column("agent_messages", "draft_markdown")
    op.drop_column("agent_messages", "attachment_content_hash")
    op.drop_column("agent_messages", "attachment_object_key")
    op.drop_column("agent_messages", "attachment_size")
    op.drop_column("agent_messages", "attachment_name")

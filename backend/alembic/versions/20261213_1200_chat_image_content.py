"""为聊天保存图文正文和可恢复的会话删除状态。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "chat_image_content_20261213"
down_revision = "document_import_tasks_20261205"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_messages", sa.Column("content_parts", postgresql.JSONB(), nullable=True))
    op.add_column("agent_sessions", sa.Column("deleting", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("agent_sessions", "deleting")
    op.drop_column("agent_messages", "content_parts")

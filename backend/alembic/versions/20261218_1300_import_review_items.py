"""保存附件草稿的逐项审核方案。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "import_review_items_20261218"
down_revision = "agent_runs_20261218"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_import_tasks", sa.Column("review_items", JSONB(none_as_null=True)))


def downgrade() -> None:
    op.drop_column("document_import_tasks", "review_items")

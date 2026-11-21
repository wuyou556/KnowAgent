"""Create single-user habit memories."""
from alembic import op
import sqlalchemy as sa

revision = "user_memories_20261119"
down_revision = "drop_prerequisite_20261119"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_memories",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "category IN ('explanation_preference', 'content_preference', 'interaction_preference', "
            "'learning_habit', 'agent_usage_preference')", name="ck_user_memory_category",
        ),
        sa.CheckConstraint("length(btrim(summary)) > 0", name="ck_user_memory_summary_nonempty"),
        sa.CheckConstraint("length(btrim(content)) > 0", name="ck_user_memory_content_nonempty"),
    )
    op.create_index("idx_user_memory_category_created", "user_memories", ["category", "created_at", "id"])


def downgrade():
    op.drop_index("idx_user_memory_category_created", table_name="user_memories")
    op.drop_table("user_memories")

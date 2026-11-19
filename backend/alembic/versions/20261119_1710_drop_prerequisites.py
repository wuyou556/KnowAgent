"""Remove the unused knowledge point prerequisite relationship table."""
from alembic import op
import sqlalchemy as sa

revision = "drop_prerequisite_20261119"
down_revision = "category_unique_20261119"
branch_labels = None
depends_on = None


def upgrade():
    # Some existing installations removed the table outside Alembic.
    op.execute("DROP TABLE IF EXISTS knowledge_point_prerequisites")


def downgrade():
    # Restores the table definition only; deleted relationship data is not recoverable.
    op.create_table(
        "knowledge_point_prerequisites",
        sa.Column("knowledge_point_id", sa.UUID(), nullable=False),
        sa.Column("prerequisite_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.CheckConstraint("knowledge_point_id != prerequisite_id", name="no_self_reference"),
        sa.ForeignKeyConstraint(["knowledge_point_id"], ["knowledge_points.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["prerequisite_id"], ["knowledge_points.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("knowledge_point_id", "prerequisite_id"),
    )

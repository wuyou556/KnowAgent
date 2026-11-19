"""switch embedding tasks to chunks and remove legacy point vectors"""
from alembic import op
import sqlalchemy as sa
import pgvector.sqlalchemy

revision = "chunk_embedding_20261116"
down_revision = "knowledge_shape_20261116"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM knowledge_embedding_tasks")
    op.drop_constraint("knowledge_embedding_tasks_knowledge_point_id_fkey", "knowledge_embedding_tasks", type_="foreignkey")
    op.drop_column("knowledge_embedding_tasks", "knowledge_point_id")
    op.drop_column("knowledge_points", "embedding")
    op.add_column("knowledge_embedding_tasks", sa.Column("knowledge_chunk_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "knowledge_embedding_tasks_knowledge_chunk_id_fkey",
        "knowledge_embedding_tasks",
        "knowledge_chunks",
        ["knowledge_chunk_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.alter_column("knowledge_embedding_tasks", "knowledge_chunk_id", nullable=False)


def downgrade() -> None:
    op.add_column("knowledge_points", sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True))
    op.drop_constraint("knowledge_embedding_tasks_knowledge_chunk_id_fkey", "knowledge_embedding_tasks", type_="foreignkey")
    op.drop_column("knowledge_embedding_tasks", "knowledge_chunk_id")
    op.add_column("knowledge_embedding_tasks", sa.Column("knowledge_point_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "knowledge_embedding_tasks_knowledge_point_id_fkey",
        "knowledge_embedding_tasks",
        "knowledge_points",
        ["knowledge_point_id"],
        ["id"],
        ondelete="CASCADE",
    )

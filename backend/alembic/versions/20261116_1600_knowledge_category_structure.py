"""replace the legacy three-level knowledge tree with categories"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import pgvector.sqlalchemy


revision = "knowledge_category_20261116"
down_revision = "agent_messages_20261115"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing knowledge data is explicitly disposable for this migration.
    # Clear dependent rows through the existing ON DELETE CASCADE/SET NULL rules.
    op.execute("DELETE FROM knowledge_embedding_tasks")
    op.execute("DELETE FROM knowledge_points")

    op.drop_constraint("knowledge_points_parent_id_fkey", "knowledge_points", type_="foreignkey")
    op.drop_constraint("knowledge_points_source_id_fkey", "knowledge_points", type_="foreignkey")
    op.drop_constraint("knowledge_points_full_title_key", "knowledge_points", type_="unique")

    op.drop_column("knowledge_points", "parent_id")
    op.drop_column("knowledge_points", "level")
    op.add_column("knowledge_points", sa.Column("category_id", sa.UUID(), nullable=True))
    op.add_column("knowledge_points", sa.Column("node_type", sa.String(length=30), nullable=True))
    op.add_column("knowledge_points", sa.Column("content_titles", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("knowledge_points", sa.Column("object_key", sa.String(length=500), nullable=True))
    op.alter_column("knowledge_points", "source_id", existing_type=sa.UUID(), nullable=True)
    op.execute("UPDATE knowledge_points SET node_type = 'category'")
    op.alter_column("knowledge_points", "node_type", existing_type=sa.String(length=30), nullable=False)

    op.create_foreign_key(
        "knowledge_points_source_id_fkey",
        "knowledge_points",
        "knowledge_sources",
        ["source_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "knowledge_points_category_id_fkey",
        "knowledge_points",
        "knowledge_points",
        ["category_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        "ck_knowledge_point_node_type",
        "knowledge_points",
        "node_type IN ('category', 'knowledge_point')",
    )
    op.create_index("idx_knowledge_point_node_type", "knowledge_points", ["node_type"])
    op.create_index("idx_knowledge_point_category_id", "knowledge_points", ["category_id"])

    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("knowledge_point_id", sa.UUID(), nullable=False),
        sa.Column("chapter_key", sa.String(length=100), nullable=False),
        sa.Column("chapter_title", sa.String(length=500), nullable=False),
        sa.Column("chapter_path", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("overlap_tokens", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True),
        sa.Column("embedding_model", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["knowledge_point_id"], ["knowledge_points.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_knowledge_chunk_point_chapter",
        "knowledge_chunks",
        ["knowledge_point_id", "chapter_key", "chunk_index"],
    )


def downgrade() -> None:
    op.drop_index("idx_knowledge_chunk_point_chapter", table_name="knowledge_chunks")
    op.drop_table("knowledge_chunks")
    op.drop_index("idx_knowledge_point_category_id", table_name="knowledge_points")
    op.drop_index("idx_knowledge_point_node_type", table_name="knowledge_points")
    op.drop_constraint("ck_knowledge_point_node_type", "knowledge_points", type_="check")
    op.drop_constraint("knowledge_points_category_id_fkey", "knowledge_points", type_="foreignkey")
    op.drop_constraint("knowledge_points_source_id_fkey", "knowledge_points", type_="foreignkey")
    op.drop_column("knowledge_points", "object_key")
    op.drop_column("knowledge_points", "content_titles")
    op.drop_column("knowledge_points", "node_type")
    op.drop_column("knowledge_points", "category_id")
    op.alter_column("knowledge_points", "source_id", existing_type=sa.UUID(), nullable=False)
    op.add_column("knowledge_points", sa.Column("level", sa.SmallInteger(), nullable=True))
    op.add_column("knowledge_points", sa.Column("parent_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "knowledge_points_source_id_fkey",
        "knowledge_points",
        "knowledge_sources",
        ["source_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "knowledge_points_parent_id_fkey",
        "knowledge_points",
        "knowledge_points",
        ["parent_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint("knowledge_points_full_title_key", "knowledge_points", ["full_title"])

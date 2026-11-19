"""enforce category and knowledge point shapes"""

from alembic import op


revision = "knowledge_shape_20261116"
down_revision = "knowledge_category_20261116"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_knowledge_point_shape",
        "knowledge_points",
        "(node_type = 'category' AND category_id IS NULL AND content IS NULL AND content_titles IS NULL AND object_key IS NULL) "
        "OR (node_type = 'knowledge_point' AND category_id IS NOT NULL AND content IS NOT NULL AND object_key IS NOT NULL)",
    )
    op.create_unique_constraint(
        "uq_knowledge_chunk_point_chapter_index",
        "knowledge_chunks",
        ["knowledge_point_id", "chapter_key", "chunk_index"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_knowledge_chunk_point_chapter_index", "knowledge_chunks", type_="unique")
    op.drop_constraint("ck_knowledge_point_shape", "knowledge_points", type_="check")

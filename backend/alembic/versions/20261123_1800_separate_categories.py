"""拆分分类并移除冗余知识数据。"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "separate_categories_20261123"
down_revision = "user_memories_20261119"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("categories", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False))
    op.execute("INSERT INTO categories (id,title,created_at,updated_at) SELECT id,title,created_at,updated_at FROM knowledge_points WHERE node_type='category'")
    op.execute("CREATE UNIQUE INDEX uq_category_normalized_title ON categories (lower(regexp_replace(title, '^[[:space:]]+|[[:space:]]+$', '', 'g')))")
    for table in ("review_records", "review_sessions", "user_knowledge_states", "knowledge_supplements"):
        op.drop_table(table)
    op.drop_constraint("knowledge_points_category_id_fkey", "knowledge_points", type_="foreignkey")
    op.drop_constraint("ck_knowledge_point_shape", "knowledge_points", type_="check")
    op.drop_constraint("ck_knowledge_point_node_type", "knowledge_points", type_="check")
    op.drop_index("uq_knowledge_category_normalized_title", table_name="knowledge_points")
    op.drop_index("idx_knowledge_point_node_type", table_name="knowledge_points")
    op.execute("DELETE FROM knowledge_points WHERE node_type = 'category'")
    op.drop_column("knowledge_points", "node_type")
    for field in ("category_id", "content", "object_key"):
        op.alter_column("knowledge_points", field, nullable=False)
    op.create_foreign_key("knowledge_points_category_id_fkey", "knowledge_points", "categories", ["category_id"], ["id"], ondelete="CASCADE")
    op.drop_constraint("uq_knowledge_chunk_point_chapter_index", "knowledge_chunks", type_="unique")
    op.drop_index("idx_knowledge_chunk_point_chapter", table_name="knowledge_chunks")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM knowledge_chunks WHERE chapter_key <> 'preamble' AND chapter_key !~ '^[1-9][0-9]*$') THEN
            RAISE EXCEPTION '知识片段章节键无效，无法确定顺序';
        END IF;
    END $$""")
    op.execute("""WITH ranked AS (
        SELECT id, row_number() OVER (PARTITION BY knowledge_point_id
            ORDER BY CASE WHEN chapter_key = 'preamble' THEN 0 ELSE 1 END,
                     CASE WHEN chapter_key = 'preamble' THEN 0 ELSE chapter_key::numeric END,
                     chunk_index, id) - 1 AS new_index,
        count(*) OVER (PARTITION BY knowledge_point_id) AS new_count FROM knowledge_chunks
    ) UPDATE knowledge_chunks AS chunk SET chunk_index = ranked.new_index,
        chunk_count = ranked.new_count, embedding = NULL, embedding_model = NULL,
        embedding_status = 'pending_embedding', embedding_error = NULL,
        embedding_retry_count = 0, embedding_started_at = NULL,
        embedding_completed_at = NULL, embedding_claim_id = NULL
    FROM ranked WHERE chunk.id = ranked.id""")
    op.drop_column("knowledge_chunks", "chapter_key")
    op.drop_column("knowledge_chunks", "chapter_path")
    op.create_unique_constraint("uq_knowledge_chunk_point_index", "knowledge_chunks", ["knowledge_point_id", "chunk_index"])


def downgrade():
    raise RuntimeError("该迁移删除了历史数据和向量，无法无损降级，请从备份恢复")

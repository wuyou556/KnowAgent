"""增加认证限流和用户数据归属。"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "user_ownership_20261126"
down_revision = "auth_foundation_20261126"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("auth_rate_limits",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("window_start", sa.TIMESTAMP(timezone=True), primary_key=True),
        sa.Column("count", sa.Integer, nullable=False))
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM knowledge_sources) OR EXISTS (SELECT 1 FROM categories)
        OR EXISTS (SELECT 1 FROM knowledge_points) OR EXISTS (SELECT 1 FROM agent_sessions)
        OR EXISTS (SELECT 1 FROM user_memories) THEN
        RAISE EXCEPTION '旧业务数据没有用户归属，请使用新的空数据库';
      END IF;
    END $$""")
    for table in ("knowledge_sources", "categories", "knowledge_points", "agent_sessions", "user_memories"):
        op.add_column(table, sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False))
        op.create_foreign_key(f"fk_{table}_user_id", table, "users", ["user_id"], ["id"], ondelete="CASCADE")
        op.create_index(f"idx_{table}_user_id", table, ["user_id"])
    op.create_index("idx_sources_user_created", "knowledge_sources", ["user_id", "created_at", "id"])
    op.create_index("idx_sessions_user_updated", "agent_sessions", ["user_id", "updated_at", "id"])
    op.create_index("idx_memories_user_category", "user_memories", ["user_id", "category", "created_at", "id"])
    op.create_index("idx_points_user_category", "knowledge_points", ["user_id", "category_id"])
    op.drop_constraint("knowledge_sources_content_hash_key", "knowledge_sources", type_="unique")
    op.create_unique_constraint("uq_source_user_hash", "knowledge_sources", ["user_id", "content_hash"])
    op.create_unique_constraint("uq_source_user_id", "knowledge_sources", ["user_id", "id"])
    op.create_unique_constraint("uq_category_user_id", "categories", ["user_id", "id"])
    op.drop_index("uq_category_normalized_title", table_name="categories")
    op.execute("CREATE UNIQUE INDEX uq_category_user_normalized_title ON categories (user_id, lower(regexp_replace(title, '^[[:space:]]+|[[:space:]]+$', '', 'g')))")
    op.drop_constraint("knowledge_points_source_id_fkey", "knowledge_points", type_="foreignkey")
    op.drop_constraint("knowledge_points_category_id_fkey", "knowledge_points", type_="foreignkey")
    op.create_foreign_key("fk_point_user_category", "knowledge_points", "categories", ["user_id", "category_id"], ["user_id", "id"], ondelete="CASCADE")
    op.execute("ALTER TABLE knowledge_points ADD CONSTRAINT fk_point_user_source FOREIGN KEY (user_id, source_id) REFERENCES knowledge_sources (user_id, id) ON DELETE SET NULL (source_id)")


def downgrade():
    raise RuntimeError("多用户归属迁移不支持降级，请恢复备份")

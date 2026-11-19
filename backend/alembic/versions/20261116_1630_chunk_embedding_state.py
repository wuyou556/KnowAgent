"""store embedding queue state directly on knowledge_chunks"""
from alembic import op
import sqlalchemy as sa

revision = "chunk_state_20261116"
down_revision = "chunk_embedding_20261116"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("knowledge_chunks", sa.Column("embedding_status", sa.String(20), nullable=False, server_default="pending_embedding"))
    op.add_column("knowledge_chunks", sa.Column("embedding_error", sa.Text(), nullable=True))
    op.add_column("knowledge_chunks", sa.Column("embedding_retry_count", sa.SmallInteger(), nullable=False, server_default="0"))
    op.add_column("knowledge_chunks", sa.Column("embedding_started_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.add_column("knowledge_chunks", sa.Column("embedding_completed_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.add_column("knowledge_chunks", sa.Column("embedding_claim_id", sa.UUID(), nullable=True))
    # A running task has no valid claim in the new queue: requeue it. A
    # completed task with no vector must be retried. Pick the newest old task
    # deterministically when several exist for the same chunk.
    op.execute("""
        UPDATE knowledge_chunks AS c
        SET embedding_status = CASE
                WHEN t.status = 'embedding' THEN 'pending_embedding'
                WHEN t.status = 'completed' AND c.embedding IS NULL THEN 'pending_embedding'
                WHEN t.status IN ('pending_embedding', 'completed', 'failed') THEN t.status
                ELSE 'pending_embedding' END,
            embedding_error = t.error,
            embedding_retry_count = t.retry_count,
            embedding_started_at = CASE WHEN t.status = 'embedding' THEN NULL ELSE t.started_at END,
            embedding_completed_at = CASE WHEN t.status = 'embedding' OR (t.status = 'completed' AND c.embedding IS NULL) THEN NULL ELSE t.completed_at END
        FROM (
            SELECT DISTINCT ON (knowledge_chunk_id) * FROM knowledge_embedding_tasks
            ORDER BY knowledge_chunk_id, created_at DESC, id DESC
        ) AS t
        WHERE c.id = t.knowledge_chunk_id
    """)
    op.execute("""
        UPDATE knowledge_chunks SET embedding_status = 'completed'
        WHERE embedding IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM knowledge_embedding_tasks t WHERE t.knowledge_chunk_id = knowledge_chunks.id
        )
    """)
    op.create_check_constraint("ck_chunk_embedding_status", "knowledge_chunks", "embedding_status IN ('pending_embedding', 'embedding', 'completed', 'failed')")
    op.create_check_constraint("ck_chunk_embedding_retry_count", "knowledge_chunks", "embedding_retry_count >= 0")
    op.create_index("idx_chunk_embedding_pending", "knowledge_chunks", ["embedding_status", "created_at", "id"])
    op.drop_table("knowledge_embedding_tasks")


def downgrade() -> None:
    op.create_table(
        "knowledge_embedding_tasks",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("knowledge_chunk_id", sa.UUID(), sa.ForeignKey("knowledge_chunks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.execute("""
        INSERT INTO knowledge_embedding_tasks (id, knowledge_chunk_id, status, error, retry_count, created_at, started_at, completed_at)
        SELECT gen_random_uuid(), id, CASE WHEN embedding_status = 'embedding' THEN 'pending_embedding' ELSE embedding_status END,
            embedding_error, embedding_retry_count, created_at,
            CASE WHEN embedding_status = 'embedding' THEN NULL ELSE embedding_started_at END, embedding_completed_at
        FROM knowledge_chunks
    """)
    op.create_index("idx_embed_task_pending", "knowledge_embedding_tasks", ["status", "created_at"])
    op.drop_index("idx_chunk_embedding_pending", table_name="knowledge_chunks")
    op.drop_constraint("ck_chunk_embedding_retry_count", "knowledge_chunks", type_="check")
    op.drop_constraint("ck_chunk_embedding_status", "knowledge_chunks", type_="check")
    for column in ("embedding_claim_id", "embedding_completed_at", "embedding_started_at", "embedding_retry_count", "embedding_error", "embedding_status"):
        op.drop_column("knowledge_chunks", column)

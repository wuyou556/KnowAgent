"""remove_knowledge_chunks_table

Revision ID: 5de7ba51e34f
Revises: 6b08b938ed2c
Create Date: 2026-10-04 22:55:20.798680

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from pgvector.sqlalchemy import Vector


# revision identifiers, used by Alembic.
revision = '5de7ba51e34f'
down_revision = '6b08b938ed2c'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 删除 knowledge_chunks 表（不再需要分块，knowledge_points 已经够细）
    op.drop_table('knowledge_chunks')


def downgrade() -> None:
    # 回滚时重新创建 knowledge_chunks 表
    op.create_table('knowledge_chunks',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('knowledge_point_id', sa.UUID(), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('chunk_index', sa.Integer(), nullable=False),
        sa.Column('token_count', sa.Integer(), nullable=True),
        sa.Column('embedding', Vector(1024), nullable=True),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('updated_at', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['knowledge_point_id'], ['knowledge_points.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )

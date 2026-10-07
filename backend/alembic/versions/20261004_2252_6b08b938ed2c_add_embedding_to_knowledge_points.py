"""add_embedding_to_knowledge_points

Revision ID: 6b08b938ed2c
Revises: 02c58254237a
Create Date: 2026-10-04 22:52:15.039486

"""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


# revision identifiers, used by Alembic.
revision = '6b08b938ed2c'
down_revision = '02c58254237a'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 为 knowledge_points 表添加 embedding 字段
    op.add_column('knowledge_points',
        sa.Column('embedding', Vector(1024), nullable=True)
    )


def downgrade() -> None:
    # 回滚时删除 embedding 字段
    op.drop_column('knowledge_points', 'embedding')

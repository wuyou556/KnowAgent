"""replace_original_content_with_object_storage

Revision ID: 94adc481d62f
Revises: 5de7ba51e34f
Create Date: 2026-10-07 16:56:38.971564

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '94adc481d62f'
down_revision = '5de7ba51e34f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. 清空表（开发阶段，级联删除关联数据）
    op.execute('TRUNCATE TABLE knowledge_sources CASCADE')

    # 2. 添加新字段（直接设为 NOT NULL）
    op.add_column('knowledge_sources',
        sa.Column('object_key', sa.String(length=500), nullable=False))
    op.add_column('knowledge_sources',
        sa.Column('file_size', sa.Integer(), nullable=False))

    # 3. 删除旧字段
    op.drop_column('knowledge_sources', 'original_content')


def downgrade() -> None:
    # 恢复旧字段
    op.add_column('knowledge_sources', sa.Column('original_content', sa.Text(), nullable=True))

    # 删除新字段
    op.drop_column('knowledge_sources', 'file_size')
    op.drop_column('knowledge_sources', 'object_key')

    # 将旧字段设为 NOT NULL
    op.alter_column('knowledge_sources', 'original_content', nullable=False)

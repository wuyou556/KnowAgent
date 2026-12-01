"""移除旧的附件表和知识来源表。"""

from alembic import op


revision = "remove_legacy_sources_20261201"
down_revision = "7d1af7189bce"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 先删除引用来源表的旧附件表，再解除知识点上的来源外键和字段。
    op.drop_table("agent_attachments")
    op.drop_constraint("fk_point_user_source", "knowledge_points", type_="foreignkey")
    op.drop_column("knowledge_points", "source_id")
    op.drop_table("knowledge_sources")


def downgrade() -> None:
    raise RuntimeError("旧附件和知识来源表已由消息附件与消息草稿取代，不支持降级")

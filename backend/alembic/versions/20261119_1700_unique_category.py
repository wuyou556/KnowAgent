"""Enforce unique normalized Category names without touching existing rows."""
from alembic import op
from sqlalchemy import text

revision = 'category_unique_20261119'
down_revision = 'chunk_state_20261116'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if not op.get_context().as_sql:
        duplicates = bind.execute(text("""SELECT lower(regexp_replace(title, '^[[:space:]]+|[[:space:]]+$', '', 'g')) AS name, count(*) AS n
            FROM knowledge_points WHERE node_type = 'category'
            GROUP BY lower(regexp_replace(title, '^[[:space:]]+|[[:space:]]+$', '', 'g')) HAVING count(*) > 1 ORDER BY name""")).all()
        if duplicates:
            raise RuntimeError('Category names conflict; resolve before migration: ' + repr(duplicates))
    op.execute("CREATE UNIQUE INDEX uq_knowledge_category_normalized_title ON knowledge_points (lower(regexp_replace(title, '^[[:space:]]+|[[:space:]]+$', '', 'g'))) WHERE node_type = 'category'")


def downgrade():
    op.execute('DROP INDEX uq_knowledge_category_normalized_title')

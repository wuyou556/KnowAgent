"""Migration and schema checks run only in an isolated PostgreSQL schema."""
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config.base import get_database_settings
from app.models.user_memory import UserMemory


@pytest.fixture
def isolated_pg():
    root = create_engine(get_database_settings().DATABASE_URL)
    schema = 'test_user_memory_' + uuid4().hex
    with root.begin() as c:
        c.execute(text(f'CREATE SCHEMA "{schema}"'))
        c.execute(text(f'CREATE TABLE "{schema}".alembic_version (version_num varchar(32) NOT NULL PRIMARY KEY)'))
    url = root.url.update_query_dict({'options': f'-csearch_path={schema},public'})
    engine = create_engine(url)
    config = Config()
    config.set_main_option('script_location', str(Path(__file__).resolve().parents[1] / 'alembic'))
    config.set_main_option('sqlalchemy.url', url.render_as_string(hide_password=False).replace('%', '%%'))
    try:
        command.upgrade(config, 'drop_prerequisite_20261119')
        with engine.connect() as c:
            assert c.execute(text('SELECT current_schema()')).scalar_one() == schema
            assert c.execute(text('SELECT to_regclass(:table)'), {'table': f'{schema}.alembic_version'}).scalar_one() is not None
        yield engine, config, schema
    finally:
        engine.dispose()
        with root.begin() as c:
            c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        root.dispose()


def test_upgrade_orm_and_downgrade(isolated_pg):
    engine, config, schema = isolated_pg
    command.upgrade(config, 'user_memories_20261119')
    assert inspect(engine).has_table('user_memories', schema=schema)
    with Session(engine) as db:
        rows = [UserMemory(category=cat, summary='摘要 ' + cat, content='完整记忆') for cat in (
            'explanation_preference', 'content_preference', 'interaction_preference',
            'learning_habit', 'agent_usage_preference')]
        db.add_all(rows)
        db.commit()
        assert len(db.scalars(select(UserMemory)).all()) == 5
        assert all(row.id and row.created_at and row.updated_at for row in rows)
        assert all(row.created_at.tzinfo is not None for row in rows)
    command.downgrade(config, 'drop_prerequisite_20261119')
    assert not inspect(engine).has_table('user_memories', schema=schema)
    command.upgrade(config, 'user_memories_20261119')
    assert inspect(engine).has_table('user_memories', schema=schema)


@pytest.mark.parametrize('category,summary,content', [
    ('not_a_category', 'summary', 'content'),
    ('learning_habit', '', 'content'),
    ('learning_habit', '   ', 'content'),
    ('learning_habit', 'summary', ''),
    ('learning_habit', 'summary', '   '),
    ('learning_habit', None, 'content'),
    ('learning_habit', 'summary', None),
])
def test_invalid_memory_is_rejected(isolated_pg, category, summary, content):
    engine, config, _ = isolated_pg
    command.upgrade(config, 'user_memories_20261119')
    with Session(engine) as db:
        db.add(UserMemory(category=category, summary=summary, content=content))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

"""在隔离的 PostgreSQL 模式中验证任务迁移和单进程限制。"""

from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config.base import get_database_settings
from app.models.agent import AgentRun, AgentRunEvent, AgentSession
from app.models.auth import User
from app.services import agent_runs


@pytest.mark.postgres
def test_agent_run_migration_roundtrip_and_active_session_constraint():
    root = create_engine(get_database_settings().DATABASE_URL)
    schema = 'test_agent_runs_' + uuid4().hex
    with root.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection.execute(text(f'CREATE TABLE "{schema}".alembic_version (version_num varchar(32) NOT NULL PRIMARY KEY)'))
    url = root.url.update_query_dict({'options': f'-csearch_path={schema},public'})
    engine = create_engine(url)
    config = Config()
    config.set_main_option('script_location', str(Path(__file__).resolve().parents[3] / 'alembic'))
    config.set_main_option('sqlalchemy.url', url.render_as_string(hide_password=False).replace('%', '%%'))
    try:
        command.upgrade(config, 'conversation_summary_20261216')
        command.upgrade(config, 'agent_runs_20261218')
        with Session(engine) as db:
            user_id, session_id, run_id = uuid4(), uuid4(), uuid4()
            db.add(User(id=user_id, username='迁移测试', password_hash='test'))
            db.flush()
            db.add(AgentSession(id=session_id, user_id=user_id))
            db.flush()
            db.add(AgentRun(id=run_id, session_id=session_id, turn_id=uuid4(), status='running'))
            db.commit()
            db.add(AgentRun(session_id=session_id, turn_id=uuid4()))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            run = db.get(AgentRun, run_id)
            agent_runs.finish(db, run, 'succeeded', {'final_response': '已完成'})
            db.commit()
            assert db.get(AgentRunEvent, (run_id, 1)).payload['final_response'] == '已完成'
            db.add(AgentRun(session_id=session_id, turn_id=uuid4()))
            db.commit()
        command.upgrade(config, 'import_review_items_20261218')
        review_column = next(c for c in inspect(engine).get_columns('document_import_tasks', schema=schema) if c['name'] == 'review_items')
        assert review_column['nullable']
        command.downgrade(config, 'agent_runs_20261218')
        assert 'review_items' not in {c['name'] for c in inspect(engine).get_columns('document_import_tasks', schema=schema)}
        command.downgrade(config, 'conversation_summary_20261216')
        inspector = inspect(engine)
        assert not inspector.has_table('agent_runs', schema=schema)
        assert not inspector.has_table('agent_run_events', schema=schema)
        assert 'origin_run_id' not in {c['name'] for c in inspector.get_columns('document_import_tasks', schema=schema)}
    finally:
        engine.dispose()
        with root.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        root.dispose()


@pytest.mark.postgres
def test_process_guard_rejects_second_connection_and_releases_lock(monkeypatch):
    # 使用独立锁键，避免与本机运行中的应用竞争。
    engine = create_engine(get_database_settings().DATABASE_URL)
    monkeypatch.setattr(agent_runs, 'engine', engine)
    monkeypatch.setattr(agent_runs, '_PROCESS_LOCK_KEY', int.from_bytes(uuid4().bytes[:8], 'big', signed=True))
    try:
        with agent_runs.agent_process_guard():
            with pytest.raises(RuntimeError, match='仅支持一个 FastAPI 进程'):
                with agent_runs.agent_process_guard():
                    pytest.fail('第二个进程获得了同一把锁')
        with agent_runs.agent_process_guard():
            pass
    finally:
        engine.dispose()

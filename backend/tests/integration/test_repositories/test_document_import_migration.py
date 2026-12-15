"""在隔离 schema 验证旧消息附件和草稿迁移。"""

import importlib.util
from pathlib import Path
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text

from app.config.base import get_database_settings


def test_migrate_legacy_attachments_and_drafts():
    engine = create_engine(get_database_settings().DATABASE_URL)
    schema = "test_document_import_" + uuid4().hex
    path = Path(__file__).resolve().parents[3] / "alembic" / "versions" / "20261205_1200_document_import_tasks.py"
    spec = importlib.util.spec_from_file_location("document_import_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    image_spec = importlib.util.spec_from_file_location(
        "chat_image_migration", path.with_name("20261213_1200_chat_image_content.py"),
    )
    image_migration = importlib.util.module_from_spec(image_spec)
    image_spec.loader.exec_module(image_migration)
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
            connection.execute(text("CREATE TABLE agent_sessions (id uuid PRIMARY KEY)"))
            connection.execute(text("""
                CREATE TABLE agent_messages (
                    id uuid PRIMARY KEY, session_id uuid NOT NULL REFERENCES agent_sessions(id),
                    turn_id uuid NOT NULL, role varchar(20) NOT NULL, content text NOT NULL,
                    created_at timestamptz NOT NULL DEFAULT now(),
                    attachment_name varchar(255), attachment_size bigint, attachment_object_key varchar(500),
                    attachment_content_hash varchar(64), draft_markdown text, draft_revision integer,
                    draft_status varchar(32), draft_error text, draft_confirmed_revision integer,
                    CONSTRAINT ck_agent_message_attachment_consistent CHECK (true),
                    CONSTRAINT ck_agent_message_draft_consistent CHECK (true),
                    UNIQUE(session_id, turn_id, role)
                )
            """))
            sid, turn, unmatched_turn, source, display, unmatched = (uuid4() for _ in range(6))
            connection.execute(text("INSERT INTO agent_sessions VALUES (:id)"), {"id": sid})
            connection.execute(text("""
                INSERT INTO agent_messages (id, session_id, turn_id, role, content, attachment_name, attachment_size, attachment_object_key, attachment_content_hash)
                VALUES (:id, :sid, :turn, 'user', '', '测试.md', 5, '文件.md', :digest)
            """), {"id": source, "sid": sid, "turn": turn, "digest": "a" * 64})
            connection.execute(text("""
                INSERT INTO agent_messages (id, session_id, turn_id, role, content, draft_markdown, draft_revision, draft_status)
                VALUES (:id, :sid, :turn, 'assistant', '', '# 分类', 2, 'awaiting_review')
            """), {"id": display, "sid": sid, "turn": turn})
            connection.execute(text("""
                INSERT INTO agent_messages (id, session_id, turn_id, role, content, draft_markdown, draft_revision, draft_status)
                VALUES (:id, :sid, :turn, 'assistant', '', '无来源草稿', 1, 'awaiting_review')
            """), {"id": unmatched, "sid": sid, "turn": unmatched_turn})
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
            attachment = connection.execute(text("SELECT attachments FROM agent_messages WHERE id=:id"), {"id": source}).scalar_one()[0]
            tasks = connection.execute(text("SELECT source_message_id, source_attachment_id, display_message_id, draft_markdown, draft_revision FROM document_import_tasks")).mappings().all()
            assert len(tasks) == 1
            assert tasks[0]["source_message_id"] == source
            assert str(tasks[0]["source_attachment_id"]) == attachment["attachment_id"]
            assert tasks[0]["display_message_id"] == display
            assert tasks[0]["draft_markdown"] == "# 分类" and tasks[0]["draft_revision"] == 2
            assert connection.execute(text("SELECT count(*) FROM agent_messages")).scalar_one() == 3
            with Operations.context(MigrationContext.configure(connection)):
                image_migration.upgrade()
            assert connection.execute(text("SELECT COUNT(*) FROM agent_messages WHERE content_parts IS NULL")).scalar_one() == 3
            assert connection.execute(text("SELECT deleting FROM agent_sessions")).scalar_one() is False
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()

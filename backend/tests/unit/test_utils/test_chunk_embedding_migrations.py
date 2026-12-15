from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config.base import get_database_settings


pytestmark = pytest.mark.postgres


@pytest.fixture
def isolated_database():
    """使用临时 PostgreSQL Schema 验证历史迁移。"""
    root_engine = create_engine(get_database_settings().DATABASE_URL)
    schema = "test_chunk_" + uuid4().hex
    with root_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection.execute(text(f'CREATE TABLE "{schema}".alembic_version (version_num varchar(32) NOT NULL PRIMARY KEY)'))
    url = root_engine.url.update_query_dict({"options": f"-csearch_path={schema},public"})
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[3] / "alembic"))
    config.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False).replace("%", "%%"))
    engine = create_engine(url)
    try:
        command.upgrade(config, "chunk_embedding_20261116")
        with engine.connect() as connection:
            assert connection.execute(text("select current_schema()")).scalar_one() == schema
            assert connection.execute(text("select to_regclass(:name)"), {"name": f"{schema}.knowledge_embedding_tasks"}).scalar_one() is not None
        yield engine, config
    finally:
        engine.dispose()
        with root_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        root_engine.dispose()


def test_migrates_old_task_states_without_losing_vectors(isolated_database):
    engine, config = isolated_database
    with engine.begin() as c:
        category, point, chunk, task = (uuid4() for _ in range(4))
        now = datetime.now(timezone.utc)
        c.execute(text("INSERT INTO knowledge_points(id,node_type,title,full_title,created_at,updated_at) VALUES (:id,'category','C','C',:now,:now)"), {"id":category,"now":now})
        c.execute(text("INSERT INTO knowledge_points(id,category_id,node_type,title,full_title,content,object_key,created_at,updated_at) VALUES (:id,:cat,'knowledge_point','P','C/P','content','key',:now,:now)"), {"id":point,"cat":category,"now":now})
        c.execute(text("INSERT INTO knowledge_chunks(id,knowledge_point_id,chapter_key,chapter_title,chapter_path,chunk_index,chunk_count,content,token_count,overlap_tokens,content_hash,created_at,updated_at) VALUES (:id,:point,'1','title','[]',0,1,'body',1,0,:hash,:now,:now)"), {"id":chunk,"point":point,"hash":"a"*64,"now":now})
        c.execute(text("INSERT INTO knowledge_embedding_tasks(id,knowledge_chunk_id,status,retry_count,error,created_at,started_at) VALUES (:id,:chunk,'embedding',2,'temporary',:now,:now)"), {"id":task,"chunk":chunk,"now":now})
        completed_chunk, completed_task = uuid4(), uuid4()
        vector = "[" + ",".join(["0.125"] * 1024) + "]"
        c.execute(text("INSERT INTO knowledge_chunks(id,knowledge_point_id,chapter_key,chapter_title,chapter_path,chunk_index,chunk_count,content,token_count,overlap_tokens,content_hash,embedding,embedding_model,created_at,updated_at) VALUES (:id,:point,'2','title','[]',0,1,'body',1,0,:hash,CAST(:vector AS vector),'old-model',:now,:now)"), {"id":completed_chunk,"point":point,"hash":"b"*64,"vector":vector,"now":now})
        c.execute(text("INSERT INTO knowledge_embedding_tasks(id,knowledge_chunk_id,status,retry_count,created_at,completed_at) VALUES (:id,:chunk,'completed',0,:now,:now)"), {"id":completed_task,"chunk":completed_chunk,"now":now})
    command.upgrade(config, "chunk_state_20261116")
    with engine.connect() as c:
        row = c.execute(text("SELECT embedding_status,embedding_retry_count,embedding_error,embedding_started_at,embedding_claim_id FROM knowledge_chunks WHERE id=:id"), {"id":chunk}).one()
        assert tuple(row) == ("pending_embedding", 2, "temporary", None, None)
        completed = c.execute(text("SELECT embedding_status,embedding_model,embedding IS NOT NULL,embedding_completed_at FROM knowledge_chunks WHERE id=:id"), {"id":completed_chunk}).one()
        assert tuple(completed) == ("completed", "old-model", True, now)
        assert c.execute(text("SELECT to_regclass('knowledge_embedding_tasks')")).scalar() is None


def test_category_split_migration_and_cascade(isolated_database):
    """迁移保留知识片段，重置向量并保持分类级联。"""
    engine, config = isolated_database
    command.upgrade(config, "user_memories_20261119")
    category, point, first, second = (uuid4() for _ in range(4))
    now = datetime.now(timezone.utc)
    vector = "[" + ",".join(["0.125"] * 1024) + "]"
    with engine.begin() as c:
        c.execute(text("INSERT INTO knowledge_points(id,node_type,title,full_title,created_at,updated_at) VALUES (:id,'category','分类','分类',:now,:now)"), {"id": category, "now": now})
        c.execute(text("INSERT INTO knowledge_points(id,category_id,node_type,title,full_title,content,object_key,created_at,updated_at) VALUES (:id,:cat,'knowledge_point','知识','分类/知识','正文','key',:now,:now)"), {"id": point, "cat": category, "now": now})
        for cid, key in ((first, 'preamble'), (second, '1')):
            c.execute(text("""INSERT INTO knowledge_chunks(id,knowledge_point_id,chapter_key,chapter_title,chapter_path,chunk_index,chunk_count,content,token_count,overlap_tokens,content_hash,embedding,embedding_model,embedding_status,created_at,updated_at)
                VALUES (:id,:point,:key,'标题','[]',0,1,'正文',1,0,:hash,CAST(:vector AS vector),'model','completed',:now,:now)"""),
                {"id": cid, "point": point, "key": key, "hash": "a" * 64, "vector": vector, "now": now})
    command.upgrade(config, "separate_categories_20261123")
    with engine.begin() as c:
        assert c.execute(text("SELECT title FROM categories WHERE id=:id"), {"id": category}).scalar_one() == '分类'
        rows = c.execute(text("SELECT id,chunk_index,chunk_count,embedding IS NULL,embedding_status FROM knowledge_chunks WHERE knowledge_point_id=:id ORDER BY chunk_index"), {"id": point}).all()
        assert rows == [(first, 0, 2, True, 'pending_embedding'), (second, 1, 2, True, 'pending_embedding')]
        for table in ('review_records', 'review_sessions', 'user_knowledge_states', 'knowledge_supplements'):
            assert c.execute(text("SELECT to_regclass(:name)"), {"name": table}).scalar() is None
        cols = c.execute(text("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='knowledge_chunks'")).scalars().all()
        assert 'chapter_key' not in cols and 'chapter_path' not in cols
        c.execute(text("DELETE FROM categories WHERE id=:id"), {"id": category})
        assert c.execute(text("SELECT count(*) FROM knowledge_points WHERE id=:id"), {"id": point}).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM knowledge_chunks WHERE knowledge_point_id=:id"), {"id": point}).scalar_one() == 0

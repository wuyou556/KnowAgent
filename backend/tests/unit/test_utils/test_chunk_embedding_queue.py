import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config.base import get_database_settings
from app.crud.chunk_embedding import claim_next_batch, mark_failed, reset_stale
from app.models.knowledge import Category, KnowledgeChunk, KnowledgePoint


@pytest.fixture
def isolated_database():
    """Exercise real PostgreSQL migrations without touching the application's schema."""
    root_engine = create_engine(get_database_settings().DATABASE_URL)
    schema = "test_chunk_" + uuid4().hex
    with root_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection.execute(text(f'CREATE TABLE "{schema}".alembic_version (version_num varchar(32) NOT NULL PRIMARY KEY)'))
    url = root_engine.url.update_query_dict({"options": f"-csearch_path={schema},public"})
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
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


def make_chunk(db, *, with_vector=False):
    category = Category(id=uuid4(), title="Python")
    point = KnowledgePoint(id=uuid4(), category_id=category.id, title="async", full_title="Python/async", content="# Async", content_titles=[], object_key="x")
    db.add(category)
    db.flush()
    db.add(point)
    db.flush()
    chunk = KnowledgeChunk(id=uuid4(), knowledge_point_id=point.id, chapter_title="Async", chunk_index=0, chunk_count=1, content="# Async", token_count=2, overlap_tokens=0, content_hash="a" * 64, embedding=[0.1] * 1024 if with_vector else None)
    return point, chunk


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


def test_claim_retry_and_stale_worker_cannot_overwrite(monkeypatch, isolated_database):
    engine, config = isolated_database
    command.upgrade(config, "head")
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as db:
        _, chunk = make_chunk(db)
        db.add(chunk)
        db.commit()
        chunk_id = chunk.id
        first = claim_next_batch(db)
        assert len(first) == 1 and first[0][0] == chunk_id
        assert claim_next_batch(db) == []
        db.execute(text("UPDATE knowledge_chunks SET embedding_started_at = :old WHERE id = :id"), {"old":datetime.now(timezone.utc)-timedelta(minutes=60), "id":chunk_id})
        db.commit()
        assert reset_stale(db, 30) == 1
        second = claim_next_batch(db)
        assert second[0][1] != first[0][1]
        mark_failed(db, first, "stale failure")
        db.expire_all()
        current = db.get(KnowledgeChunk, chunk_id)
        assert current.embedding_status == "embedding" and current.embedding_claim_id == second[0][1]
        mark_failed(db, second, "test failure")
        db.expire_all()
        current = db.get(KnowledgeChunk, chunk_id)
        assert current.embedding_status == "pending_embedding" and current.embedding_retry_count == 2


def test_worker_writes_vector_and_completed_state(monkeypatch, isolated_database):
    engine, config = isolated_database
    command.upgrade(config, "head")
    from app.worker import embed
    class FakeEmbeddings:
        settings = SimpleNamespace(QWEN_EMBEDDING_MODEL="test-model")
        async def embeddings_batch(self, texts):
            return [[0.125] * 1024 for _ in texts]
    monkeypatch.setattr(embed, "_embeddings", FakeEmbeddings())
    with sessionmaker(bind=engine)() as db:
        _, chunk = make_chunk(db)
        db.add(chunk)
        db.commit()
        chunk_id = chunk.id
        assert asyncio.run(embed.process_once(db)) is True
        db.expire_all()
        saved = db.get(KnowledgeChunk, chunk_id)
        assert saved.embedding_status == "completed"
        assert saved.embedding_model == "test-model"
        assert len(saved.embedding) == 1024
        assert saved.embedding_claim_id is None
        assert saved.embedding_completed_at is not None


def test_locked_chunk_is_not_claimed_by_another_worker(isolated_database):
    engine, config = isolated_database
    command.upgrade(config, "head")
    Session = sessionmaker(bind=engine)
    with Session() as seed:
        _, chunk = make_chunk(seed)
        seed.add(chunk)
        seed.commit()
        chunk_id = chunk.id
    with Session() as first, Session() as second:
        first.execute(text("SELECT id FROM knowledge_chunks WHERE id=:id FOR UPDATE"), {"id": chunk_id}).one()
        assert claim_next_batch(second) == []
        first.rollback()
        assert claim_next_batch(second)[0][0] == chunk_id


def test_failed_worker_retries_without_writing_vector(monkeypatch, isolated_database):
    engine, config = isolated_database
    command.upgrade(config, "head")
    from app.worker import embed
    class BrokenEmbeddings:
        settings = SimpleNamespace(QWEN_EMBEDDING_MODEL="test-model")
        async def embeddings_batch(self, texts):
            raise RuntimeError("provider unavailable")
    monkeypatch.setattr(embed, "_embeddings", BrokenEmbeddings())
    with sessionmaker(bind=engine)() as db:
        _, chunk = make_chunk(db)
        db.add(chunk)
        db.commit()
        chunk_id = chunk.id
        assert asyncio.run(embed.process_once(db)) is True
        db.expire_all()
        saved = db.get(KnowledgeChunk, chunk_id)
        assert saved.embedding is None
        assert saved.embedding_status == "pending_embedding"
        assert saved.embedding_retry_count == 1
        assert saved.embedding_error == "provider unavailable"
        assert saved.embedding_claim_id is None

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
    command.upgrade(config, "head")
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

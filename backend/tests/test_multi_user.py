"""多用户隔离的 PostgreSQL 集成测试，数据位于临时模式。"""
import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine, text, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.auth import User, LoginSession
from app.models.knowledge import KnowledgeSource, Category, KnowledgePoint
from app.agent.graph import build_graph
from tests.agent_fakes import make_llm
import app.api.v1.auth as auth_module
import app.tools.knowledge.tools as knowledge_tools
import app.tools.user_memory.tools as memory_tools


@pytest.fixture
def environment(monkeypatch, tmp_path):
    root = create_engine(get_settings().DATABASE_URL)
    schema = 'test_multiuser_' + uuid4().hex
    with root.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        conn.execute(text(f'CREATE TABLE "{schema}".alembic_version (version_num varchar(32) NOT NULL PRIMARY KEY)'))
    url = root.url.update_query_dict({'options': f'-csearch_path={schema},public'})
    engine = create_engine(url)
    cfg = Config()
    cfg.set_main_option('script_location', str(Path(__file__).resolve().parents[1] / 'alembic'))
    cfg.set_main_option('sqlalchemy.url', url.render_as_string(hide_password=False).replace('%', '%%'))
    command.upgrade(cfg, 'head')
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    def get_test_db():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = get_test_db
    monkeypatch.setattr(auth_module, 'SessionLocal', factory)
    monkeypatch.setattr(knowledge_tools, 'SessionLocal', factory)
    monkeypatch.setattr(memory_tools, 'SessionLocal', factory)
    monkeypatch.setattr(get_settings(), 'UPLOAD_DIR', str(tmp_path))
    app.state.agent_graph = build_graph(make_llm([AIMessage(content='第一轮'), AIMessage(content='第二轮')]), checkpointer=InMemorySaver())
    try:
        yield factory
    finally:
        app.dependency_overrides.pop(get_db, None)
        del app.state.agent_graph
        engine.dispose()
        with root.begin() as conn:
            assert schema.startswith('test_multiuser_') and len(schema) == len('test_multiuser_') + 32
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        root.dispose()


def client():
    return TestClient(app, headers={'Origin': 'http://localhost:5173'})


def register(c, name):
    response = c.post('/api/v1/auth/register', json={'username': name, 'password': '安全密码示例123456789'})
    assert response.status_code == 201, response.text
    return response.json()


def test_two_users_auth_upload_source_and_chat_isolation(environment):
    anonymous = client()
    assert anonymous.get('/api/v1/sources').status_code == 401
    assert anonymous.post('/api/v1/auth/register', json={'username': 'abc', 'password': '安全密码示例123456789'}, headers={'Origin': 'https://bad.example'}).status_code == 403
    a, b = client(), client()
    user_a, user_b = register(a, ' Alice '), register(b, 'bob')
    assert user_a['username'] == 'alice' and user_a['id'] != user_b['id']
    assert a.get('/api/v1/auth/me').json() == user_a
    with environment() as db:
        session = db.scalar(select(LoginSession).where(LoginSession.user_id == user_a['id']))
        assert session.token_hash != a.cookies.get('knowagent_session')
    upload_a = a.post('/api/v1/upload/markdown', files={'file': ('same.md', b'## A\ntext', 'text/markdown')})
    upload_b = b.post('/api/v1/upload/markdown', files={'file': ('same.md', b'## A\ntext', 'text/markdown')})
    assert upload_a.status_code == upload_b.status_code == 200
    source_a, source_b = upload_a.json()['source_id'], upload_b.json()['source_id']
    assert source_a != source_b
    assert a.get('/api/v1/sources').json()['total'] == 1
    assert b.get('/api/v1/sources').json()['total'] == 1
    assert b.get(f'/api/v1/sources/{source_a}').status_code == 404
    assert b.get(f'/api/v1/sources/{source_a}/result').status_code == 404
    assert b.post(f'/api/v1/sources/{source_a}/reject').status_code == 404
    with environment() as db:
        for source_id in (source_a, source_b):
            source = db.get(KnowledgeSource, source_id)
            source.parse_status = 'awaiting_confirm'
        db.commit()
    draft = {'categories': [{'category_id': None, 'title': 'Python', 'knowledge_points': [{'title': '秘密', 'content': '## 秘密\n正文'}]}]}
    assert b.post(f'/api/v1/sources/{source_a}/confirm', json=draft).status_code == 404
    assert a.post(f'/api/v1/sources/{source_a}/confirm', json=draft).status_code == 200
    assert b.post(f'/api/v1/sources/{source_b}/confirm', json=draft).status_code == 200
    tree_a = a.get('/api/v1/knowledge-points').json()
    tree_b = b.get('/api/v1/knowledge-points').json()
    point_a = tree_a['categories'][0]['knowledge_points'][0]['id']
    assert tree_b['categories'][0]['title'] == 'Python'
    assert b.get(f'/api/v1/knowledge-points/{point_a}').status_code == 404
    with environment() as db:
        cat_b = db.scalar(select(Category).where(Category.user_id == user_b['id']))
        with pytest.raises(IntegrityError):
            db.add(KnowledgePoint(user_id=user_a['id'], category_id=cat_b.id, title='x', full_title='x', content='x', object_key='x'))
            db.commit()
    session_a = a.post('/api/v1/agent/sessions', json={}).json()['session_id']
    assert b.get(f'/api/v1/agent/sessions/{session_a}/messages').status_code == 404
    assert b.post('/api/v1/agent/chat', json={'session_id': session_a, 'turn_id': str(uuid4()), 'message': '你好'}).status_code == 404
    first = a.post('/api/v1/agent/chat', json={'session_id': session_a, 'turn_id': str(uuid4()), 'message': '你好'})
    assert first.status_code == 200 and 'agent_completed' in first.text
    second = a.post('/api/v1/agent/chat', json={'session_id': session_a, 'turn_id': str(uuid4()), 'message': '继续'})
    assert second.status_code == 200 and 'agent_completed' in second.text
    assert len(a.get(f'/api/v1/agent/sessions/{session_a}/messages').json()['messages']) == 4
    assert a.post('/api/v1/auth/logout').status_code == 204
    assert a.get('/api/v1/auth/me').status_code == 401
    assert b.get('/api/v1/auth/me').json() == user_b


def test_cookie_and_auth_failures(environment):
    c = client()
    r = c.post('/api/v1/auth/register', json={'username': 'Carol', 'password': '安全密码示例123456789'})
    assert r.status_code == 201
    assert 'httponly' in r.headers['set-cookie'].lower()
    assert 'samesite=lax' in r.headers['set-cookie'].lower()
    assert r.headers['cache-control'] == 'no-store'
    assert c.post('/api/v1/auth/logout').status_code == 204
    assert c.post('/api/v1/auth/logout').status_code == 204
    bad = c.post('/api/v1/auth/login', json={'username': 'carol', 'password': '完全错误的密码123456789'})
    unknown = c.post('/api/v1/auth/login', json={'username': 'nobody', 'password': '完全错误的密码123456789'})
    assert bad.status_code == unknown.status_code == 401 and bad.json() == unknown.json()
    short = c.post('/api/v1/auth/login', json={'username': 'carol', 'password': '短密码'})
    assert short.status_code == 401 and short.json() == bad.json()
    invalid = c.post('/api/v1/auth/register', json={'username': 'x', 'password': '机密'})
    assert invalid.status_code == 422 and '机密' not in invalid.text


def test_tools_and_vector_retrieval_are_scoped_concurrently(environment):
    from uuid import UUID
    from app.agent.context import AgentContext
    from app.models.knowledge import KnowledgeChunk
    from app.models.user_memory import UserMemory
    from app.crud.knowledge_retrieval import query_similar_knowledge_chunks
    from app.tools.registry import ToolRegistry
    from app.tools.executor import ToolExecutor
    from app.tools.knowledge.tools import register_knowledge_tools
    from app.tools.user_memory.tools import register_user_memory_tools

    a, b = client(), client()
    ua, ub = register(a, 'alice'), register(b, 'bob')
    ida, idb = UUID(ua['id']), UUID(ub['id'])
    with environment() as db:
        ca, cb = Category(user_id=ida, title='共同'), Category(user_id=idb, title='共同')
        db.add_all([ca, cb]); db.flush()
        pa = KnowledgePoint(user_id=ida, category_id=ca.id, title='甲秘密', full_title='共同/甲秘密', content='## 甲秘密\n甲内容', object_key='a')
        pb = KnowledgePoint(user_id=idb, category_id=cb.id, title='乙秘密', full_title='共同/乙秘密', content='## 乙秘密\n乙内容', object_key='b')
        db.add_all([pa, pb]); db.flush()
        for point in (pa, pb):
            db.add(KnowledgeChunk(knowledge_point_id=point.id, chapter_title='秘密', chunk_index=0, chunk_count=1, content=point.content, token_count=3, content_hash='1'*64, embedding=[1.0]+[0.0]*1023, embedding_status='completed'))
        db.add_all([UserMemory(user_id=ida, category='learning_habit', summary='甲习惯', content='甲内容'), UserMemory(user_id=idb, category='learning_habit', summary='乙习惯', content='乙内容')])
        db.commit()
        pa_id = pa.id
        rows_a = query_similar_knowledge_chunks(db, [1.0]+[0.0]*1023, ida, top_k=1)
        rows_b = query_similar_knowledge_chunks(db, [1.0]+[0.0]*1023, idb, top_k=1)
        assert rows_a[0].KnowledgePoint.id == pa.id
        assert rows_b[0].KnowledgePoint.id == pb.id
        assert query_similar_knowledge_chunks(db, [1.0]+[0.0]*1023, idb, category=ca.id) == []
    registry = ToolRegistry(); register_knowledge_tools(registry); register_user_memory_tools(registry)
    executor = ToolExecutor(registry)
    async def run():
        ctx_a, ctx_b = AgentContext(ida, uuid4()), AgentContext(idb, uuid4())
        return await asyncio.gather(
            executor.execute('search_knowledge_points', {'keyword': '秘密'}, ctx_a),
            executor.execute('search_knowledge_points', {'keyword': '秘密'}, ctx_b),
            executor.execute('get_user_context', {}, ctx_a),
            executor.execute('get_user_context', {}, ctx_b),
            executor.execute('get_knowledge_outline', {'knowledge_point_id': str(pa_id)}, ctx_b),
            executor.execute('get_user_context', {}),
        )
    ra, rb, ma, mb, denied, no_context = asyncio.run(run())
    assert ra.ok and '甲秘密' in ra.content and '乙秘密' not in ra.content
    assert rb.ok and '乙秘密' in rb.content and '甲秘密' not in rb.content
    assert ma.ok and '甲习惯' in ma.content and '乙习惯' not in ma.content
    assert mb.ok and '乙习惯' in mb.content and '甲习惯' not in mb.content
    assert not denied.ok and not no_context.ok


def test_auth_rate_limit_and_revoked_session(environment):
    c = client(); user = register(c, 'alice')
    for _ in range(8):
        r = c.post('/api/v1/auth/login', json={'username': 'alice', 'password': '完全错误的密码123456789'})
        assert r.status_code == 401
    r = c.post('/api/v1/auth/login', json={'username': 'alice', 'password': '完全错误的密码123456789'})
    assert r.status_code == 429 and int(r.headers['retry-after']) > 0
    with environment() as db:
        account = db.get(User, user['id']); account.is_active = False; db.commit()
    assert c.get('/api/v1/auth/me').status_code == 401


def test_real_postgres_checkpointer_scopes_users(environment):
    import sys
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from app.agent.context import AgentContext
    from app.agent.service import stream_agent

    uri = environment.kw['bind'].url.render_as_string(hide_password=False).replace('postgresql+psycopg://', 'postgresql://')
    user_a, user_b, sid = uuid4(), uuid4(), uuid4()

    async def run():
        async with AsyncPostgresSaver.from_conn_string(uri) as saver:
            await saver.setup()
            llm = make_llm([AIMessage(content='一'), AIMessage(content='二')])
            graph = build_graph(llm, checkpointer=saver)
            first = [e async for e in stream_agent(graph, str(sid), '你好', user_a)]
            second = [e async for e in stream_agent(graph, str(sid), '继续', user_a)]
            assert any(e['type'] == 'agent_completed' for e in first)
            assert any(e['type'] == 'agent_completed' for e in second)
            assert len(llm.calls[1]) > len(llm.calls[0])
            config_a = {'configurable': {'thread_id': f'{user_a}:{sid}'}}
            config_b = {'configurable': {'thread_id': f'{user_b}:{sid}'}}
            assert await saver.aget_tuple(config_a) is not None
            assert await saver.aget_tuple(config_b) is None
    if sys.platform == 'win32':
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(run())
    else:
        asyncio.run(run())


def test_tool_context_arrives_from_graph(environment):
    from uuid import UUID
    from app.agent.context import AgentContext
    from app.models.user_memory import UserMemory
    from app.tools.registry import ToolRegistry
    from app.tools.user_memory.tools import register_user_memory_tools
    user = register(client(), 'alice')
    uid = UUID(user['id'])
    with environment() as db:
        db.add(UserMemory(user_id=uid, category='learning_habit', summary='专属记忆', content='私有内容'))
        db.commit()
    llm = make_llm([AIMessage(content='', tool_calls=[{'name': 'get_user_context', 'args': {}, 'id': 'call-one'}]), AIMessage(content='已完成')])
    registry = ToolRegistry(); register_user_memory_tools(registry)
    graph = build_graph(llm, registry)
    sid = uuid4()
    async def run():
        return await graph.ainvoke({'session_id': str(sid), 'messages': [{'role': 'user', 'content': '请帮忙'}]}, context=AgentContext(uid, sid))
    result = asyncio.run(run())
    messages = result['messages']
    assert any('专属记忆' in m.text for m in messages if getattr(m, 'type', '') == 'tool')


def test_migration_refuses_existing_unowned_data():
    from sqlalchemy.exc import DBAPIError
    root = create_engine(get_settings().DATABASE_URL)
    schema = 'test_multiuser_' + uuid4().hex
    with root.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        conn.execute(text(f'CREATE TABLE "{schema}".alembic_version (version_num varchar(32) NOT NULL PRIMARY KEY)'))
    url = root.url.update_query_dict({'options': f'-csearch_path={schema},public'})
    engine = create_engine(url)
    cfg = Config()
    cfg.set_main_option('script_location', str(Path(__file__).resolve().parents[1] / 'alembic'))
    cfg.set_main_option('sqlalchemy.url', url.render_as_string(hide_password=False).replace('%', '%%'))
    try:
        command.upgrade(cfg, 'auth_foundation_20261126')
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO categories (id,title,created_at,updated_at) VALUES (:id,'原有分类',now(),now())"), {'id': uuid4()})
        with pytest.raises(DBAPIError):
            command.upgrade(cfg, 'head')
        with engine.connect() as conn:
            assert conn.execute(text('SELECT count(*) FROM categories')).scalar_one() == 1
            assert conn.execute(text("SELECT count(*) FROM information_schema.columns WHERE table_schema=:s AND table_name='categories' AND column_name='user_id'"), {'s': schema}).scalar_one() == 0
    finally:
        engine.dispose()
        with root.begin() as conn:
            assert schema.startswith('test_multiuser_') and len(schema) == len('test_multiuser_') + 32
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        root.dispose()


def test_rate_limit_uses_rolling_window(environment):
    import hashlib
    from datetime import datetime, timedelta, timezone
    from app.models.auth import AuthRateLimit

    key = hashlib.sha256(b"register:ip:testclient").hexdigest()
    with environment() as db:
        db.add(AuthRateLimit(key=key, window_start=datetime.now(timezone.utc) - timedelta(minutes=14), count=5))
        db.commit()
    response = client().post('/api/v1/auth/register', json={'username': 'alice', 'password': '安全密码示例123456789'})
    assert response.status_code == 429
    assert 1 <= int(response.headers['retry-after']) <= 61


def test_agent_attachment_is_scoped_to_user_and_session(environment):
    from uuid import UUID
    from app.exceptions import NotFoundError, ValidationError
    from app.services.agent_attachment_service import AgentAttachmentService

    a, b = client(), client()
    ua, ub = register(a, 'alice'), register(b, 'bob')
    sid_a = a.post('/api/v1/agent/sessions', json={}).json()['session_id']
    sid_a2 = a.post('/api/v1/agent/sessions', json={}).json()['session_id']
    sid_b = b.post('/api/v1/agent/sessions', json={}).json()['session_id']
    with environment() as db:
        service = AgentAttachmentService(db, UUID(ua['id']), UUID(sid_a))
        attachment = asyncio.run(service.upload('笔记.md', '# 个人笔记'.encode('utf-8')))
        assert service.get(attachment.id).filename == '笔记.md'
        assert attachment.object_key.startswith(f"users/{ua['id']}/agent-attachments/{sid_a}/")
        with pytest.raises(NotFoundError):
            AgentAttachmentService(db, UUID(ua['id']), UUID(sid_a2)).get(attachment.id)
        with pytest.raises(NotFoundError):
            AgentAttachmentService(db, UUID(ub['id']), UUID(sid_a)).get(attachment.id)
        with pytest.raises(NotFoundError):
            AgentAttachmentService(db, UUID(ub['id']), UUID(sid_b)).get(attachment.id)
        with pytest.raises(ValidationError):
            asyncio.run(service.upload('笔记.txt', b'content'))


def test_attachment_http_and_import_tool(environment, monkeypatch):
    from uuid import UUID
    from app.agent.context import AgentContext
    from app.tools.knowledge import import_tools
    from app.models.knowledge import KnowledgeSource
    from app.crud.task import claim_next_source
    monkeypatch.setattr(import_tools, 'SessionLocal', environment)
    a, b = client(), client()
    ua, ub = register(a, 'alice'), register(b, 'bob')
    sid = a.post('/api/v1/agent/sessions', json={}).json()['session_id']
    other = a.post('/api/v1/agent/sessions', json={}).json()['session_id']
    url = f'/api/v1/agent/sessions/{sid}/attachments'
    uploaded = a.post(url, files={'file': ('note.md', b'# test\ntext', 'text/markdown')})
    assert uploaded.status_code == 201, uploaded.text
    aid = uploaded.json()['id']
    assert uploaded.json()['status'] == 'uploaded'
    assert len(a.get(url).json()) == 1
    assert b.get(url).status_code == 404
    assert b.post(url, files={'file': ('note.md', b'text', 'text/markdown')}).status_code == 404
    assert a.get(f'/api/v1/agent/sessions/{other}/attachments').json() == []
    ctx = AgentContext(UUID(ua['id']), UUID(sid))
    assert import_tools.list_attachments(import_tools.EmptyArgs(), ctx)[0]['attachment_id'] == aid
    result = import_tools.start_import(import_tools.ImportArgs(attachment_id=aid), ctx)
    assert result['status'] == 'pending'
    assert import_tools.start_import(import_tools.ImportArgs(attachment_id=aid), ctx)['status'] == 'pending'
    assert a.get(url).json()[0]['status'] == 'pending'
    with environment() as db:
        claimed = claim_next_source(db)
        assert claimed is not None and claimed.user_id == UUID(ua['id'])
        assert claimed.parse_status == 'parsing'
    from app.exceptions import NotFoundError
    with pytest.raises(NotFoundError):
        import_tools.start_import(import_tools.ImportArgs(attachment_id=aid), AgentContext(UUID(ub['id']), UUID(sid)))
    with pytest.raises(NotFoundError):
        import_tools.start_import(import_tools.ImportArgs(attachment_id=aid), AgentContext(UUID(ua['id']), UUID(other)))


def test_import_from_real_agent_graph_requires_user_confirmation(environment, monkeypatch):
    from uuid import UUID
    from app.agent.context import AgentContext
    from app.tools.knowledge import import_tools
    from app.tools.registry import ToolRegistry
    monkeypatch.setattr(import_tools, 'SessionLocal', environment)
    c = client(); user = register(c, 'alice')
    sid = c.post('/api/v1/agent/sessions', json={}).json()['session_id']
    endpoint = f'/api/v1/agent/sessions/{sid}/attachments'
    upload = c.post(endpoint, files={'file': ('note.md', b'# test\ntext', 'text/markdown')})
    aid = upload.json()['id']
    llm = make_llm([
        AIMessage(content='',tool_calls=[{'name':'list_chat_attachments','args':{},'id':'list'}]),
        AIMessage(content='',tool_calls=[{'name':'start_knowledge_import','args':{'attachment_id':aid},'id':'import'}]),
        AIMessage(content='已经创建任务，请等待确认。'),
    ])
    registry = ToolRegistry(); import_tools.register_import_tools(registry)
    async def run():
        return await build_graph(llm, registry).ainvoke({'messages':[{'role':'user','content':'请把文件导入知识库'}], 'session_id':sid}, context=AgentContext(UUID(user['id']),UUID(sid)))
    state = asyncio.run(run())
    assert state['final_response'] == '已经创建任务，请等待确认。'
    attachment = c.get(endpoint).json()[0]
    assert attachment['status'] == 'pending'
    source_id = attachment['source_id']
    assert not c.get('/api/v1/knowledge-points').json()['categories']
    from app.crud.task import claim_next_source
    from app.services.llm_parse_service import ParseService
    from tests.test_parse_service import FakeParser, make_parsed
    with environment() as db:
        source = claim_next_source(db)
        assert str(source.id) == source_id
        asyncio.run(ParseService(db, parser=FakeParser(result=make_parsed())).parse(source))
    assert c.get(endpoint).json()[0]['status'] == 'awaiting_confirm'
    draft = {'categories': [{'category_id':None,'title':'测试','knowledge_points':[{'title':'知识','content':'# 知识\n正文'}]}]}
    assert c.post(f'/api/v1/sources/{source_id}/confirm',json=draft).status_code == 200
    assert c.get(endpoint).json()[0]['status'] == 'confirmed'
    assert len(c.get('/api/v1/knowledge-points').json()['categories']) == 1

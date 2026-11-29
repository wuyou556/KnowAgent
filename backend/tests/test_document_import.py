import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.exceptions import ConflictError
from app.models.knowledge import Category, KnowledgePoint, KnowledgeSource
from app.schemas.knowledge_parse import ParsedKnowledge
from app.services.knowledge_service import KnowledgeService, LocalFileStorage
from app.services.llm_parse_service import ParseService
from app.utils.document_splitter import UnsafeMarkdown, split_h2_document


class DB:
    def __init__(self, categories=()): self.categories = categories
    def execute(self, stmt): return SimpleNamespace(all=lambda: self.categories)


class Storage:
    def __init__(self, value): self.value = value
    async def read(self, key): return self.value.encode('utf-8')


class Parser:
    def __init__(self, assignments=None, error=None):
        self.assignments, self.error, self.calls, self.fallback = assignments, error, [], []
    async def classify_headings(self, payload):
        self.calls.append(payload)
        if self.error: raise self.error
        return {'assignments': self.assignments}
    async def parse_markdown(self, value, categories):
        self.fallback.append((value, categories))
        return {'categories': [{'category_id': None, 'title': 'Fallback',
                                'knowledge_points': [{'title': 'P', 'content': 'LLM content'}]}]}


def run_parse(monkeypatch, markdown, parser, categories=()):
    result = {}
    monkeypatch.setattr('app.services.llm_parse_service.save_parsed_result',
                        lambda db, source_id, draft: result.update(draft))
    service = ParseService(DB(categories), parser=parser, storage=Storage(markdown))
    asyncio.run(service.parse(SimpleNamespace(id=uuid4(), user_id=uuid4(), name='doc.md', object_key='source.md')))
    return result


def test_sections_follow_h2_and_keep_original_text():
    markdown = '# Root\n\n## Same\nintro\n### Child\nbody\n````py\n## fake\n```\n````\n## Same\nsecond\n# Other\n\nSecond\n------\nlast\n'
    points = split_h2_document(markdown)
    assert [p['title'] for p in points] == ['Same', 'Same', 'Second']
    assert [p['path'] for p in points] == [['Root', 'Same'], ['Root', 'Same'], ['Other', 'Second']]
    assert points[0]['content'] == '## Same\nintro\n### Child\nbody\n````py\n## fake\n```\n````'
    assert points[2]['content'] == 'Second\n------\nlast'


@pytest.mark.parametrize('markdown', ['intro\n## one\nbody', '# Root\nintro\n## one\nbody', '# Only\nbody', '## X\n```\nunclosed'])
def test_unsafe_structure_is_not_silently_dropped(markdown):
    with pytest.raises(UnsafeMarkdown): split_h2_document(markdown)


def test_classification_uses_metadata_only_and_preserves_slices(monkeypatch):
    category_id = uuid4()
    parser = Parser([{'heading_id': 'h2', 'category_id': str(category_id), 'new_category': None},
                     {'heading_id': 'h1', 'category_id': str(category_id), 'new_category': None}])
    markdown = '# Theme\n\n## Same\nSECRET BODY\n### Hidden\nbody\n## Same\nnext'
    result = run_parse(monkeypatch, markdown, parser, [SimpleNamespace(id=category_id, title='Python')])
    assert len(parser.calls) == 1 and not parser.fallback
    assert 'SECRET BODY' not in json.dumps(parser.calls, ensure_ascii=False)
    assert 'Hidden' not in json.dumps(parser.calls, ensure_ascii=False)
    assert result['parse_method'] == 'heading_classification' and result['fallback_reason'] is None
    category = result['categories'][0]
    assert category['category_id'] == str(category_id)
    assert [p['content'] for p in category['knowledge_points']] == ['## Same\nSECRET BODY\n### Hidden\nbody', '## Same\nnext']


@pytest.mark.parametrize('assignments', [[], [{'heading_id': 'wrong', 'category_id': None, 'new_category': 'New'}],
    [{'heading_id': 'h1', 'category_id': None, 'new_category': 'Existing'}],
    [{'heading_id': 'h1', 'category_id': str(uuid4()), 'new_category': None}]])
def test_invalid_classification_falls_back(monkeypatch, assignments):
    parser = Parser(assignments)
    result = run_parse(monkeypatch, '## Point\nbody', parser, [SimpleNamespace(id=uuid4(), title='Existing')])
    assert result['parse_method'] == 'full_text_fallback'
    assert result['fallback_reason'] and len(parser.fallback) == 1


def test_structure_fallback_skips_classifier(monkeypatch):
    parser = Parser([])
    result = run_parse(monkeypatch, '# Root\nintro', parser)
    assert result['parse_method'] == 'full_text_fallback' and not parser.calls


def test_模型调用值错误不触发兜底(monkeypatch):
    parser = Parser(error=ValueError("模型调用参数错误"))
    with pytest.raises(ValueError, match="模型调用参数错误"):
        run_parse(monkeypatch, "## 标题\n正文", parser)
    assert not parser.fallback


def test_network_failure_and_limits_do_not_trigger_fallback(monkeypatch):
    parser = Parser(error=TimeoutError('timeout'))
    with pytest.raises(TimeoutError): run_parse(monkeypatch, '## A\ntext', parser)
    assert not parser.fallback
    parser = Parser([])
    with pytest.raises(ValueError): run_parse(monkeypatch, ''.join(f'## {i}\nx\n' for i in range(201)), parser)
    with pytest.raises(ValueError): run_parse(monkeypatch, '# title\n' + 'a' * 65536, parser)
    assert not parser.calls and not parser.fallback


@pytest.fixture
def isolated_pg(request):
    root = create_engine(get_settings().DATABASE_URL)
    schema = 'test_doc_' + uuid4().hex
    with root.begin() as c:
        c.execute(text(f'CREATE SCHEMA "{schema}"'))
        c.execute(text(f'CREATE TABLE "{schema}".alembic_version (version_num varchar(32) NOT NULL PRIMARY KEY)'))
    url = root.url.update_query_dict({'options': f'-csearch_path={schema},public'})
    engine = create_engine(url)
    config = Config()
    config.set_main_option('script_location', str(Path(__file__).resolve().parents[1] / 'alembic'))
    config.set_main_option('sqlalchemy.url', url.render_as_string(hide_password=False).replace('%', '%%'))
    try:
        command.upgrade(config, getattr(request, 'param', 'head'))
        with engine.connect() as c:
            assert c.execute(text('select current_schema()')).scalar_one() == schema
        yield engine
    finally:
        engine.dispose()
        with root.begin() as c: c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        root.dispose()


def test_category_confirmation_and_unique_constraint(isolated_pg, tmp_path):
    with Session(isolated_pg, expire_on_commit=False) as db:
        existing = Category(id=uuid4(), title='Python')
        source = KnowledgeSource(id=uuid4(), name='s.md', source_type='markdown', content_hash=uuid4().hex * 2,
                                 object_key='src', file_size=1, parse_status='awaiting_confirm', parsed_result={'categories': []})
        db.add_all([existing, source]); db.commit()
        service = KnowledgeService(db); service.storage = LocalFileStorage(str(tmp_path))
        draft = ParsedKnowledge.model_validate({'categories': [
            {'category_id': str(existing.id), 'title': 'ignored', 'knowledge_points': [{'title':'A','content':'## A\nText'}]},
            {'category_id': None, 'title': 'New', 'knowledge_points': [{'title':'B','content':'## B\nText'}]}]})
        service.confirm_source(source.id, draft)
        point = db.query(KnowledgePoint).filter_by(title='A').one()
        assert point.category_id == existing.id and point.full_title == 'Python/A'
        assert (tmp_path / point.object_key).read_text(encoding='utf-8') == point.content
        db.add(Category(id=uuid4(), title=' python '))
        with pytest.raises(IntegrityError): db.commit()
        db.rollback()
        source.parse_status = 'awaiting_confirm'; source.parsed_result = {'categories': []}; db.commit()
        conflict = ParsedKnowledge.model_validate({'categories': [
            {'category_id': None, 'title': 'Unique', 'knowledge_points': [{'title':'C','content':'## C'}]},
            {'category_id': None, 'title': ' PYTHON ', 'knowledge_points': [{'title':'D','content':'## D'}]}]})
        with pytest.raises(ConflictError): service.confirm_source(source.id, conflict)
        assert db.get(KnowledgeSource, source.id).parse_status == 'awaiting_confirm'
        assert db.query(KnowledgePoint).filter_by(title='C').count() == 0
        assert len(list(tmp_path.rglob('*.md'))) == 2


def test_confirm_contract_requires_category_id():
    from pydantic import ValidationError as SchemaError
    with pytest.raises(SchemaError):
        ParsedKnowledge.model_validate({'categories': [{'title': 'A', 'knowledge_points': []}]})
    parsed = ParsedKnowledge.model_validate({'categories': [{'category_id': None, 'title': 'A', 'knowledge_points': []}]})
    assert parsed.categories[0].category_id is None


def test_missing_category_and_duplicate_names_preserve_draft(isolated_pg, tmp_path):
    with Session(isolated_pg, expire_on_commit=False) as db:
        source = KnowledgeSource(id=uuid4(), name='s.md', source_type='markdown', content_hash=uuid4().hex * 2,
                                 object_key='src', file_size=1, parse_status='awaiting_confirm', parsed_result={'categories': []})
        db.add(source); db.commit()
        service = KnowledgeService(db); service.storage = LocalFileStorage(str(tmp_path))
        missing = ParsedKnowledge.model_validate({'categories': [{'category_id': str(uuid4()), 'title': 'A',
                              'knowledge_points': [{'title': 'B', 'content': '## B'}]}]})
        with pytest.raises(ConflictError): service.confirm_source(source.id, missing)
        assert db.get(KnowledgeSource, source.id).parsed_result == {'categories': []}
        assert not list(tmp_path.rglob('*.md'))


def test_limits_for_categories_and_prompt_bytes(monkeypatch):
    parser = Parser([])
    categories = [SimpleNamespace(id=uuid4(), title=f'Category {i}') for i in range(201)]
    with pytest.raises(ValueError): run_parse(monkeypatch, '## A\nx', parser, categories)
    with pytest.raises(ValueError): run_parse(monkeypatch, '## ' + 'x' * (32 * 1024) + '\ntext', parser)
    assert not parser.calls and not parser.fallback


@pytest.mark.parametrize("isolated_pg", ["chunk_state_20261116"], indirect=True)
def test_migration_refuses_existing_duplicate_categories(isolated_pg):
    config = Config()
    config.set_main_option('script_location', str(Path(__file__).resolve().parents[1] / 'alembic'))
    config.set_main_option('sqlalchemy.url', isolated_pg.url.render_as_string(hide_password=False).replace('%', '%%'))
    with isolated_pg.begin() as c:
        for title in ('Existing', ' existing '):
            c.execute(text("INSERT INTO knowledge_points(id,node_type,title,full_title,created_at,updated_at) VALUES (:id,'category',:title,:title,now(),now())"), {'id': uuid4(), 'title': title})
    with pytest.raises(RuntimeError, match='Category names conflict'):
        command.upgrade(config, 'head')
    with isolated_pg.connect() as c:
        assert c.execute(text("SELECT count(*) FROM knowledge_points WHERE node_type='category'")).scalar_one() == 2


def test_concurrent_category_insert_conflicts(isolated_pg):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    first_inserted, second_started = Event(), Event()
    def first():
        with isolated_pg.begin() as c:
            c.execute(text("INSERT INTO categories(id,title,created_at,updated_at) VALUES (:id,'Concurrent',now(),now())"), {'id': uuid4()})
            first_inserted.set()
            assert second_started.wait(5)
    def second():
        assert first_inserted.wait(5)
        second_started.set()
        try:
            with isolated_pg.begin() as c:
                c.execute(text("INSERT INTO categories(id,title,created_at,updated_at) VALUES (:id,' concurrent ',now(),now())"), {'id': uuid4()})
        except IntegrityError:
            return 'conflict'
        return 'created'
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(first), pool.submit(second)
        a.result(timeout=10)
        assert b.result(timeout=10) == 'conflict'


def test_source_http_contract(isolated_pg):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database import get_db
    source_id = uuid4()
    with Session(isolated_pg) as db:
        source = KnowledgeSource(id=source_id, name='api.md', source_type='markdown', content_hash=uuid4().hex * 2,
                                 object_key='src', file_size=1, parse_status='awaiting_confirm',
                                 parsed_result={'categories': [], 'parse_method': 'heading_classification', 'fallback_reason': None})
        db.add(source); db.commit()
    def override_db():
        with Session(isolated_pg) as session:
            yield session
    app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(app)
        result = client.get(f'/api/v1/sources/{source_id}/result')
        assert result.status_code == 200
        assert result.json()['parsed_result']['parse_method'] == 'heading_classification'
        bad = client.post(f'/api/v1/sources/{source_id}/confirm', json={'categories': [{'title': 'A', 'knowledge_points': []}]})
        assert bad.status_code == 422
        missing = client.post(f'/api/v1/sources/{source_id}/confirm', json={'categories': [{'category_id': str(uuid4()), 'title': 'A', 'knowledge_points': [{'title': 'B', 'content': '## B'}]}]})
        assert missing.status_code == 409 and missing.json()['error_code'] == 'CONFLICT'
        assert client.get(f'/api/v1/sources/{source_id}/result').json()['parse_status'] == 'awaiting_confirm'
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.parametrize("isolated_pg", ["drop_prerequisite_20261119"], indirect=True)
def test_prerequisite_migration_upgrade_and_downgrade(isolated_pg):
    from app.database import Base
    assert 'knowledge_point_prerequisites' not in Base.metadata.tables
    config = Config()
    config.set_main_option('script_location', str(Path(__file__).resolve().parents[1] / 'alembic'))
    config.set_main_option('sqlalchemy.url', isolated_pg.url.render_as_string(hide_password=False).replace('%', '%%'))
    with isolated_pg.connect() as c:
        assert c.execute(text("SELECT to_regclass('knowledge_point_prerequisites')")).scalar_one() is None
    command.downgrade(config, 'category_unique_20261119')
    with isolated_pg.connect() as c:
        assert c.execute(text("SELECT to_regclass('knowledge_point_prerequisites')")).scalar_one() is not None
    command.upgrade(config, 'drop_prerequisite_20261119')
    with isolated_pg.connect() as c:
        assert c.execute(text("SELECT to_regclass('knowledge_point_prerequisites')")).scalar_one() is None
    # Re-applying upgrade also succeeds when the table was manually removed.
    command.downgrade(config, 'category_unique_20261119')
    with isolated_pg.begin() as c:
        c.execute(text('DROP TABLE knowledge_point_prerequisites'))
    command.upgrade(config, 'drop_prerequisite_20261119')

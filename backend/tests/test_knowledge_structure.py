import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

import pytest

from app.database import SessionLocal
from app.models.knowledge import Category, KnowledgeChunk, KnowledgePoint, KnowledgeSource
from app.schemas.knowledge_parse import CategoryDraft, KnowledgePointDraft, ParsedKnowledge
from app.services.knowledge_service import KnowledgeService, LocalFileStorage
from app.utils.markdown import extract_content_titles


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def make_source(db, status="confirmed"):
    source = KnowledgeSource(
        id=uuid4(),
        name="structure-test.md",
        source_type="markdown",
        content_hash=uuid4().hex * 2,
        object_key=f"sources/{uuid4().hex}.md",
        file_size=1,
        parse_status=status,
        retry_count=0,
    )
    db.add(source)
    db.commit()
    db.refresh(source)
    return source


def cleanup_source(db, source_id):
    db.query(KnowledgePoint).filter(KnowledgePoint.source_id == source_id).delete(
        synchronize_session=False
    )
    source = db.get(KnowledgeSource, source_id)
    if source is not None:
        db.delete(source)
    db.commit()


def test_markdown_titles_preserve_paths_and_ignore_fenced_headings():
    content = """# Async\n\n## Event Loop\n\n```python\n# not a heading\n```\n\n### Scheduling\n"""

    assert extract_content_titles(content) == [
        {
            "chapter_key": "1",
            "title": "Async",
            "level": 1,
            "path": ["Async"],
            "order": 1,
        },
        {
            "chapter_key": "2",
            "title": "Event Loop",
            "level": 2,
            "path": ["Async", "Event Loop"],
            "order": 2,
        },
        {
            "chapter_key": "3",
            "title": "Scheduling",
            "level": 3,
            "path": ["Async", "Event Loop", "Scheduling"],
            "order": 3,
        },
    ]


def test_category_tree_is_not_grouped_by_source_and_has_no_level(db):
    source = make_source(db)
    category = Category(id=uuid4(), title=f"测试分类-{uuid4()}")
    db.add(category)
    db.add(
        KnowledgePoint(
            id=uuid4(),
            source_id=source.id,
            category_id=category.id,
            title="异步编程",
            full_title="Python/异步编程",
            content="# 异步编程",
            content_titles=[],
            object_key="knowledge-points/example.md",
        )
    )
    db.commit()

    try:
        response = KnowledgeService(db).get_category_tree()
        item = next(item for item in response.categories if item.id == category.id)
        assert item.knowledge_points[0].source_id == source.id
        assert item.knowledge_points[0].object_key == "knowledge-points/example.md"
        assert "level" not in item.model_dump()
    finally:
        cleanup_source(db, source.id)
        db.query(Category).filter_by(id=category.id).delete()
        db.commit()


def test_confirm_persists_llm_markdown_object_key_and_titles(db):
    source = make_source(db, status="awaiting_confirm")
    service = KnowledgeService(db)
    storage_dir = Path(tempfile.mkdtemp(prefix="knowledge-structure-", dir=Path(__file__).parent))
    service.storage = LocalFileStorage(str(storage_dir))
    content = "# Async\n\n## Event Loop\n\n完整内容"
    category_title = f"测试分类-{uuid4()}"
    parsed = ParsedKnowledge(
        categories=[
            CategoryDraft(
                category_id=None,
                title=category_title,
                knowledge_points=[KnowledgePointDraft(title="异步编程", content=content)],
            )
        ]
    )

    try:
        confirmed = service.confirm_source(source.id, parsed)
        assert confirmed.parse_status == "confirmed"
        point = (
            db.query(KnowledgePoint)
            .filter(KnowledgePoint.source_id == source.id)
            .one()
        )
        assert point.content == content
        assert point.object_key.startswith(f"knowledge-points/{point.id}/")
        assert (storage_dir / point.object_key).read_text(encoding="utf-8") == content
        assert point.content_titles[1]["path"] == ["Async", "Event Loop"]
        chunks = db.query(KnowledgeChunk).filter(KnowledgeChunk.knowledge_point_id == point.id).all()
        assert len(chunks) == 2
        assert sorted(chunk.chunk_index for chunk in chunks) == [0, 1]
        assert all(chunk.chunk_count == 2 for chunk in chunks)
        assert all(chunk.embedding is None and chunk.embedding_status == "pending_embedding" for chunk in chunks)
    finally:
        cleanup_source(db, source.id)
        db.query(Category).filter_by(title=category_title).delete()
        db.commit()
        shutil.rmtree(storage_dir, ignore_errors=True)


"""知识库扩展工具的范围、输出和题目来源校验。"""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import Column, DateTime, JSON, MetaData, String, Table, Text, Uuid, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.tools.knowledge.advanced_tools import (
    CompareKnowledgeArgs,
    PracticeQuestionDraft,
    PracticeQuestionRequest,
    RecentKnowledgeArgs,
    compare_knowledge_points,
    create_practice_questions,
    list_recent_knowledge_points,
)


@pytest.fixture
def knowledge_db(monkeypatch, tmp_path):
    import app.tools.knowledge.advanced_tools as tools

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata = MetaData()
    Table("categories", metadata,
          Column("id", Uuid(as_uuid=True), primary_key=True), Column("user_id", Uuid(as_uuid=True)),
          Column("title", String), Column("created_at", DateTime(timezone=True)), Column("updated_at", DateTime(timezone=True)))
    Table("knowledge_points", metadata,
          Column("id", Uuid(as_uuid=True), primary_key=True), Column("user_id", Uuid(as_uuid=True)),
          Column("category_id", Uuid(as_uuid=True)), Column("title", String), Column("full_title", String),
          Column("content", Text), Column("content_titles", JSON), Column("object_key", String),
          Column("created_at", DateTime(timezone=True)), Column("updated_at", DateTime(timezone=True)))
    metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    user_id, other_user_id, category_id, other_category_id = uuid4(), uuid4(), uuid4(), uuid4()
    now = datetime.now(timezone.utc)
    older_id, newer_id, private_id = uuid4(), uuid4(), uuid4()
    with engine.begin() as connection:
        for owner, category, title in ((user_id, category_id, "编程"), (other_user_id, other_category_id, "私有分类")):
            connection.execute(metadata.tables["categories"].insert().values(
                id=category, user_id=owner, title=title, created_at=now, updated_at=now,
            ))
        for owner, category, point_id, title, created in (
            (user_id, category_id, older_id, "旧知识", now - timedelta(days=5)),
            (user_id, category_id, newer_id, "新知识", now - timedelta(days=1)),
            (other_user_id, other_category_id, private_id, "私有知识", now),
        ):
            content = "前言\n\n# 核心\n正文 " + title + "。\n\n## 细节\n补充内容。\n"
            from app.utils.markdown import extract_content_titles
            connection.execute(metadata.tables["knowledge_points"].insert().values(
                id=point_id, user_id=owner, category_id=category, title=title, full_title=f"编程/{title}",
                content=content, content_titles=extract_content_titles(content), object_key=f"内部路径/{title}.md",
                created_at=created, updated_at=now,
            ))
    monkeypatch.setattr(tools, "SessionLocal", sessions)
    monkeypatch.setattr("app.services.knowledge_service.get_storage_settings", lambda: SimpleNamespace(UPLOAD_DIR=str(tmp_path)))
    return SimpleNamespace(engine=engine, sessions=sessions, user_id=user_id, other_user_id=other_user_id,
                           older_id=older_id, newer_id=newer_id, private_id=private_id)


def test_recent_knowledge_is_scoped_sorted_and_limited(knowledge_db):
    data = knowledge_db
    result = asyncio.run(list_recent_knowledge_points(RecentKnowledgeArgs(limit=1), SimpleNamespace(user_id=data.user_id)))
    assert result["count"] == 1
    assert result["items"][0]["id"] == str(data.newer_id)
    assert result["items"][0]["category"]["title"] == "编程"
    assert "object_key" not in json.dumps(result)
    assert asyncio.run(list_recent_knowledge_points(
        RecentKnowledgeArgs(limit=20), SimpleNamespace(user_id=data.user_id),
    ))["count"] == 2
    assert asyncio.run(list_recent_knowledge_points(
        RecentKnowledgeArgs(limit=20, days=2), SimpleNamespace(user_id=data.user_id),
    ))["count"] == 1
    assert asyncio.run(list_recent_knowledge_points(
        RecentKnowledgeArgs(limit=20), SimpleNamespace(user_id=data.other_user_id),
    ))["items"][0]["id"] == str(data.private_id)
    with pytest.raises(ValueError):
        RecentKnowledgeArgs(limit=21)
    with pytest.raises(ValueError):
        RecentKnowledgeArgs(days=366)


def test_compare_returns_only_selected_owned_chapters_with_budget(knowledge_db):
    data = knowledge_db
    args = CompareKnowledgeArgs(knowledge_points=[
        {"knowledge_point_id": str(data.newer_id), "chapter_keys": ["2"]},
        {"knowledge_point_id": str(data.older_id)},
    ])
    result = compare_knowledge_points(args, SimpleNamespace(user_id=data.user_id))
    assert len(result["knowledge_points"]) == 2
    assert [chapter["chapter_key"] for chapter in result["knowledge_points"][0]["chapters"]] == ["2"]
    assert all("object_key" not in json.dumps(point) for point in result["knowledge_points"])
    private = CompareKnowledgeArgs(knowledge_points=[
        {"knowledge_point_id": str(data.private_id)}, {"knowledge_point_id": str(data.older_id)},
    ])
    with pytest.raises(Exception, match="不存在"):
        compare_knowledge_points(private, SimpleNamespace(user_id=data.user_id))
    with pytest.raises(ValueError):
        CompareKnowledgeArgs(knowledge_points=[
            {"knowledge_point_id": str(data.older_id)}, {"knowledge_point_id": str(data.older_id)},
        ])


def test_compare_budget_is_shared_evenly_across_all_points(monkeypatch):
    from contextlib import nullcontext
    import app.tools.knowledge.advanced_tools as tools

    ids = [uuid4() for _ in range(4)]
    monkeypatch.setattr(tools, "SessionLocal", lambda: nullcontext(object()))
    monkeypatch.setattr(tools, "KnowledgeService", lambda *args: object())
    monkeypatch.setattr(tools, "_get_selected_content", lambda service, selection: {
        "id": str(selection.knowledge_point_id), "title": "主题", "full_title": "分类/主题",
        "category": "分类", "chapters": [{
            "chapter_key": "1", "title": "正文", "content": "知识内容" * 2000,
        }],
    })

    result = compare_knowledge_points(
        CompareKnowledgeArgs(knowledge_points=[{"knowledge_point_id": item} for item in ids]),
        SimpleNamespace(user_id=uuid4()),
    )
    items = result["knowledge_points"]
    assert len(items) == 4
    assert all(item["chapters"] for item in items)
    total = sum(len(chapter["content"]) for item in items for chapter in item["chapters"])
    assert total <= 12000
    assert len({item["id"] for item in items}) == 4


def test_quiz_questions_require_valid_owned_source_and_match_requested_count(knowledge_db):
    data = knowledge_db
    source_id = data.newer_id

    class StructuredModel:
        def with_structured_output(self, schema, *, method):
            assert schema is PracticeQuestionDraft
            assert method == "json_mode"
            return self

        async def ainvoke(self, messages):
            prompt = messages[0].content
            assert "恰好 1 题" in prompt
            return {"questions": [{
                "question_type": "single_choice", "question": "正文提到哪类知识？",
                "options": [{"label": "A", "text": "编程"}, {"label": "B", "text": "音乐"}],
                "answer": "A", "explanation": "来源章节讨论编程知识。",
                "source": {"knowledge_point_id": str(source_id), "chapter_key": "1"},
            }]}

    result = asyncio.run(create_practice_questions(
        PracticeQuestionRequest(knowledge_point_ids=[source_id], question_count=1, question_type="single_choice"),
        SimpleNamespace(user_id=data.user_id), model_factory=StructuredModel,
    ))
    assert result.questions[0].answer == "A"
    assert result.questions[0].source.knowledge_point_id == source_id

    class InvalidSourceModel(StructuredModel):
        async def ainvoke(self, messages):
            value = await super().ainvoke(messages)
            value["questions"][0]["source"]["chapter_key"] = "不存在的章节"
            return value

    with pytest.raises(ValueError, match="来源引用"):
        asyncio.run(create_practice_questions(
            PracticeQuestionRequest(knowledge_point_ids=[source_id], question_count=1),
            SimpleNamespace(user_id=data.user_id), model_factory=InvalidSourceModel,
        ))

    with pytest.raises(ValueError):
        PracticeQuestionRequest(knowledge_point_ids=[source_id, source_id])


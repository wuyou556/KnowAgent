import asyncio
import json
from contextlib import nullcontext
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy.exc import OperationalError

from app.agent.graph import build_graph
from app.agent.context import AgentContext
from app.tools.executor import ToolExecutor
from app.tools.knowledge.tools import MAX_KNOWLEDGE_CONTENT_CHARS, register_knowledge_tools
from app.tools.registry import ToolRegistry
from app.utils.markdown import extract_content_titles, extract_markdown_sections
from tests.integration.test_agent.agent_fakes import make_llm


@pytest.fixture
def point(monkeypatch):
    content = "前言内容\n\n# 同名\n父章节\n\n## 子章节\n子章节内容\n```python\n# 不是标题\n```\n\n# 同名\n另一个章节\n"
    point = SimpleNamespace(id=uuid4(), title="主题", full_title="分类/主题",
                            content=content, content_titles=extract_content_titles(content), object_key="points/a.md")
    monkeypatch.setattr("app.services.knowledge_service.get_knowledge_point_by_id", lambda db, id, user_id=None: point if id == point.id else None)
    monkeypatch.setattr("app.tools.knowledge.tools.SessionLocal", lambda: nullcontext(object()))
    return point


def trusted_context():
    return AgentContext(user_id=uuid4(), session_id=uuid4())


def execute(name, args):
    registry = ToolRegistry()
    register_knowledge_tools(registry)
    return asyncio.run(ToolExecutor(registry, backoff_base=0).execute(name, args, trusted_context()))


def test_outline_and_content_are_keyed_and_non_overlapping(point):
    args = {"knowledge_point_id": str(point.id)}
    result = execute("get_knowledge_outline", args)
    assert result.ok
    outline = json.loads(result.content)
    assert "object_key" not in outline
    assert "object_key" not in result.content
    assert [c["chapter_key"] for c in outline["chapters"]] == ["preamble", "1", "2", "3"]
    assert [c["path"] for c in outline["chapters"]] == [[], ["同名"], ["同名", "子章节"], ["同名"]]
    assert "父章节" not in result.content
    result = execute("get_knowledge_content", {**args, "chapter_keys": ["3", "preamble", "1", "2"]})
    assert result.ok
    chapters = json.loads(result.content)["chapters"]
    assert [c["chapter_key"] for c in chapters] == ["3", "preamble", "1", "2"]
    assert chapters[0]["content"] == "# 同名\n另一个章节\n"
    assert chapters[1]["content"] == "前言内容\n\n"
    assert chapters[2]["content"] == "# 同名\n父章节\n\n"
    assert "# 不是标题" in chapters[3]["content"]



def test_category_outline_excludes_internal_storage_keys(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from uuid import uuid4

    monkeypatch.setattr("app.tools.knowledge.tools.SessionLocal", lambda: nullcontext(object()))
    monkeypatch.setattr("app.tools.knowledge.tools.KnowledgeService.get_category_tree", lambda self: SimpleNamespace(
        categories=[SimpleNamespace(
            id=uuid4(), title="编程", knowledge_points=[SimpleNamespace(
                id=uuid4(), title="索引", full_title="数据库/索引", object_key="private/storage/path.md",
            )],
        )],
    ))
    result = execute("list_knowledge_outline", {})
    assert result.ok
    assert "private/storage/path.md" not in result.content
    assert "object_key" not in result.content
    assert json.loads(result.content)["categories"][0]["knowledge_points"][0]["full_title"] == "数据库/索引"


def test_no_heading_is_accessible_as_preamble(point):
    point.content = "没有标题的内容\n"
    point.content_titles = []
    args = {"knowledge_point_id": str(point.id)}
    outline = json.loads(execute("get_knowledge_outline", args).content)
    assert [c["chapter_key"] for c in outline["chapters"]] == ["preamble"]
    result = execute("get_knowledge_content", {**args, "chapter_keys": ["preamble"]})
    assert json.loads(result.content)["chapters"][0]["content"] == point.content


def test_knowledge_content_is_bounded_and_marks_truncation(point):
    point.content = "正文" * (MAX_KNOWLEDGE_CONTENT_CHARS // 2 + 10)
    point.content_titles = []
    args = {"knowledge_point_id": str(point.id), "chapter_keys": ["preamble"]}
    result = execute("get_knowledge_content", args)
    assert result.ok
    payload = json.loads(result.content)
    assert payload["truncated"] is True
    assert payload["chapters"][0]["truncated"] is True
    assert len(payload["chapters"][0]["content"]) == MAX_KNOWLEDGE_CONTENT_CHARS
    assert not execute("get_knowledge_content", {
        **args, "chapter_keys": ["preamble"] * 13,
    }).ok


def test_invalid_requests_and_missing_nodes(point):
    args = {"knowledge_point_id": str(point.id)}
    for chapters in ([], [""], ["1", "missing"]):
        result = execute("get_knowledge_content", {**args, "chapter_keys": chapters})
        assert not result.ok
        assert result.content == ""
    assert not execute("get_knowledge_content", args).ok
    assert not execute("get_knowledge_outline", {**args, "extra": 1}).ok
    assert not execute("get_knowledge_outline", {"knowledge_point_id": str(uuid4())}).ok


def test_inconsistent_outline_is_not_silently_used(point):
    point.content_titles[0]["title"] = "过期标题"
    for name, extra in [("get_knowledge_outline", {}), ("get_knowledge_content", {"chapter_keys": ["1"]})]:
        result = execute(name, {"knowledge_point_id": str(point.id), **extra})
        assert not result.ok
        assert result.error == "工具暂时不可用，请稍后重试。"
        assert "目录与 Markdown" not in result.error


def test_database_errors_are_sanitized(monkeypatch, point):
    def fail(*args):
        raise OperationalError("SELECT secret", {}, Exception("private details"))
    monkeypatch.setattr("app.services.knowledge_service.get_knowledge_point_by_id", fail)
    for name, extra in [("get_knowledge_outline", {}), ("get_knowledge_content", {"chapter_keys": ["1"]})]:
        result = execute(name, {"knowledge_point_id": str(point.id), **extra})
        assert not result.ok
        assert "暂时不可用" in result.error
        assert "secret" not in result.error


def test_graph_executes_outline_and_section_tools(point):
    registry = ToolRegistry()
    register_knowledge_tools(registry)
    llm = make_llm([
        AIMessage(content="", tool_calls=[{"name": "get_knowledge_outline", "args": {"knowledge_point_id": str(point.id)}, "id": "outline"}]),
        AIMessage(content="", tool_calls=[{"name": "get_knowledge_content", "args": {"knowledge_point_id": str(point.id), "chapter_keys": ["2"]}, "id": "content"}]),
        AIMessage(content="完成"),
    ])
    state = asyncio.run(build_graph(llm, registry).ainvoke({"messages": [HumanMessage("讲解子章节")], "session_id": "test"}, context=trusted_context()))
    messages = [m for m in state["messages"] if isinstance(m, ToolMessage)]
    assert [m.status for m in messages] == ["success", "success"]
    assert json.loads(messages[0].content)["chapters"][2]["chapter_key"] == "2"
    assert "子章节内容" in json.loads(messages[1].content)["chapters"][0]["content"]
    assert registry.get("get_related_knowledge") is None

@pytest.mark.postgres
def test_real_postgres_section_reads_are_scoped_to_the_transaction():
    from sqlalchemy.orm import Session
    from app.database import engine
    from app.models.knowledge import Category, KnowledgePoint
    from app.services.knowledge_service import KnowledgeService

    content = "引言\n\n# 标题\n正文\n\n## 小节\n子正文\n"
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with Session(bind=connection) as db:
                category = Category(id=uuid4(), title="测试")
                db.add(category)
                db.flush()
                point = KnowledgePoint(id=uuid4(), category_id=category.id,
                                       title="正文", full_title="测试/正文", content=content,
                                       content_titles=extract_content_titles(content), object_key="test/body.md")
                db.add(point)
                db.flush()
                service = KnowledgeService(db)
                assert [c["chapter_key"] for c in service.get_knowledge_outline(point.id)["chapters"]] == ["preamble", "1", "2"]
                assert service.get_knowledge_content(point.id, ["1"])["chapters"][0]["content"] == "# 标题\n正文\n\n"
        finally:
            transaction.rollback()


def test_long_fences_do_not_expose_inner_heading_as_section():
    markdown = "````python\n```\n# 错误标题\n```\n````\n# 正确标题\n正文\n"
    assert [item["title"] for item in extract_content_titles(markdown)] == ["正确标题"]
    sections = extract_markdown_sections(markdown)
    assert sections[1]["markdown"] == "# 正确标题\n正文\n"

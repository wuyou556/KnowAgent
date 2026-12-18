import asyncio
import json
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agent.graph import build_graph
from app.services.knowledge_service import KnowledgeService
from app.tools.executor import ToolExecutor
from app.tools.registry import ToolRegistry
from app.bootstrap.agent import build_agent_runtime
from app.tools.knowledge.tools import make_search_knowledge_points_tool
from tests.integration.test_agent.agent_fakes import make_llm


@pytest.fixture
def search_db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE knowledge_points (id CHAR(32) PRIMARY KEY, title VARCHAR(200) NOT NULL, full_title VARCHAR(500) NOT NULL, object_key VARCHAR(500))"))
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr("app.tools.knowledge.tools.SessionLocal", sessions)
    yield sessions
    engine.dispose()


def add_point(sessions, title, full_title=None):
    point_id = uuid4()
    with sessions.begin() as db:
        db.execute(text("INSERT INTO knowledge_points (id, title, full_title, object_key) VALUES (:id, :title, :full_title, :object_key)"),
                   {"id": point_id.hex, "title": title, "full_title": full_title or title, "object_key": f"points/{point_id}.md"})
    return point_id


def execute(args):
    registry = ToolRegistry()
    registry.register(make_search_knowledge_points_tool())
    return asyncio.run(ToolExecutor(registry).execute("search_knowledge_points", args))


def test_search_returns_structured_fields_and_empty_results(search_db):
    point_id = add_point(search_db, "Python 基础", "编程 / Python 基础")
    result = execute({"keyword": "  python  "})
    assert result.ok
    assert json.loads(result.content) == {"items": [{
        "id": str(point_id), "name": "Python 基础", "full_title": "编程 / Python 基础"
    }]}
    assert json.loads(execute({"keyword": "不存在"}).content) == {"items": []}


@pytest.mark.parametrize("keyword", ["", "   ", "x" * 201])
def test_invalid_keywords_are_rejected(search_db, keyword):
    result = execute({"keyword": keyword})
    assert not result.ok
    assert "参数校验失败" in result.error


def test_user_id_is_not_an_accepted_argument(search_db):
    assert not execute({"keyword": "test", "user_id": "other"}).ok


@pytest.mark.parametrize("keyword", ["%", "_", "/", "' OR 1=1 --"])
def test_special_characters_are_literal_and_do_not_inject(search_db, keyword):
    add_point(search_db, "普通标题")
    point_id = add_point(search_db, f"包含 {keyword} 字符")
    result = execute({"keyword": keyword})
    assert result.ok
    assert [item["id"] for item in json.loads(result.content)["items"]] == [str(point_id)]
    with search_db() as db:
        assert db.execute(text("SELECT count(*) FROM knowledge_points")).scalar_one() == 2


def test_limit_and_stable_order(search_db):
    for i in range(25):
        add_point(search_db, f"结果 {i:02}")
    items = json.loads(execute({"keyword": "结果"}).content)["items"]
    assert len(items) == 20
    assert [item["name"] for item in items] == [f"结果 {i:02}" for i in range(20)]


def test_database_error_is_sanitized_and_session_closed(monkeypatch):
    closed = []

    class BrokenSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            closed.append(True)

    def fail(*args):
        raise OperationalError("SELECT secret", {}, Exception("private details"))

    monkeypatch.setattr("app.tools.knowledge.tools.SessionLocal", BrokenSession)
    monkeypatch.setattr(KnowledgeService, "search_knowledge_points", fail)
    result = execute({"keyword": "测试"})
    assert not result.ok
    assert "暂时不可用" in result.error
    assert "secret" not in result.error and "private details" not in result.error
    assert closed == [True]


def test_agent_calls_registered_tool_and_receives_json(search_db):
    point_id = add_point(search_db, "线性代数", "数学 / 线性代数")
    registry = ToolRegistry()
    registry.register(make_search_knowledge_points_tool())
    llm = make_llm([
        AIMessage(content="", tool_calls=[{"name": "search_knowledge_points", "args": {"keyword": "代数"}, "id": "call_1"}]),
        AIMessage(content="完成"),
    ])
    graph = build_graph(llm, registry)
    state = asyncio.run(graph.ainvoke({"messages": [HumanMessage("搜索代数")], "session_id": "s1"}))
    message = next(m for m in state["messages"] if isinstance(m, ToolMessage))
    assert json.loads(message.content) == {"items": [{"id": str(point_id), "name": "线性代数", "full_title": "数学 / 线性代数"}]}
    assert message.status == "success"
    assert any(tool["function"]["name"] == "search_knowledge_points" for tool in llm.bound_tools)


@pytest.mark.postgres
def test_postgres_search_uses_literal_matching_and_limit():
    from app.database import engine
    from app.models.knowledge import Category, KnowledgePoint, KnowledgeSource

    token = uuid4().hex
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with sessionmaker(bind=connection)() as db:
                source = KnowledgeSource(
                    id=uuid4(), name="search-test.md", source_type="markdown",
                    content_hash=uuid4().hex * 2, object_key=token, file_size=1,
                )
                db.add(source)
                db.flush()
                category_id = uuid4()
                db.add(Category(id=category_id, title="搜索测试"))
                for i in range(25):
                    db.add(KnowledgePoint(
                        id=uuid4(), source_id=source.id, category_id=category_id,
                        title=f"{token}%{i:02}", full_title=f"搜索测试/{token}%{i:02}",
                        content="# content",
                        object_key=f"knowledge-points/{i}.md",
                    ))
                db.add(KnowledgePoint(
                    id=uuid4(), source_id=source.id, category_id=category_id,
                    title=f"{token}_other", full_title=f"搜索测试/{token}_other",
                    content="# content",
                    object_key="knowledge-points/other.md",
                ))
                db.flush()
                items = KnowledgeService(db).search_knowledge_points(f"{token}%").items
                assert len(items) == 20
                assert [item.name for item in items] == [f"{token}%{i:02}" for i in range(20)]
                assert KnowledgeService(db).search_knowledge_points(f"{token}' OR 1=1 --").items == []
        finally:
            transaction.rollback()


def test_app_lifespan_registers_search_tool(monkeypatch, agent_run_runtime):
    from contextlib import asynccontextmanager
    from fastapi import FastAPI
    from langgraph.checkpoint.memory import InMemorySaver
    from types import SimpleNamespace
    import app.main as main

    captured = {}

    @asynccontextmanager
    async def fake_checkpointer(settings):
        yield InMemorySaver()

    monkeypatch.setattr(main, "open_checkpointer", fake_checkpointer)
    monkeypatch.setattr("app.bootstrap.agent.create_chat_model", lambda: object())

    def fake_build_graph(llm, registry, checkpointer, skill_manager):
        captured["registry"] = registry
        return SimpleNamespace()

    monkeypatch.setattr("app.bootstrap.agent.build_graph", fake_build_graph)

    async def run():
        app = FastAPI()
        async with main.lifespan(app):
            assert captured["registry"].get("search_knowledge_points") is not None
            assert app.state.agent_graph is not None

    asyncio.run(run())


def test_bootstrap_registers_knowledge_tools(monkeypatch):
    captured = {}

    monkeypatch.setattr("app.bootstrap.agent.create_chat_model", lambda: object())

    def fake_build_graph(llm, registry, checkpointer, skill_manager):
        captured["llm"] = llm
        captured["registry"] = registry
        captured["checkpointer"] = checkpointer
        return "graph"

    monkeypatch.setattr("app.bootstrap.agent.build_graph", fake_build_graph)
    checkpointer = object()

    assert build_agent_runtime(checkpointer) == "graph"
    assert captured["checkpointer"] is checkpointer
    assert captured["registry"].names() == [
        "get_knowledge_content",
        "get_knowledge_outline",
        "get_user_context",
        "get_user_context_category",
        "list_import_attachments",
        "list_knowledge_outline",
        "load_skill",
        "prepare_knowledge_draft",
        "read_chat_image",
        "retrieve_knowledge",
        "search_knowledge_points",
    ]


def test_search_excludes_matching_categories(search_db):
    point_id = add_point(search_db, "Python 知识点")
    with search_db.begin() as db:
        db.execute(text("CREATE TABLE categories (id CHAR(32) PRIMARY KEY, title VARCHAR(200))"))
        db.execute(text("INSERT INTO categories (id, title) VALUES (:id, :title)"),
                   {"id": uuid4().hex, "title": "Python 分类"})
    items = json.loads(execute({"keyword": "Python"}).content)["items"]
    assert [item["id"] for item in items] == [str(point_id)]


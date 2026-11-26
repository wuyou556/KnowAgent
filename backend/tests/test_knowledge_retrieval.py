from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.schemas.knowledge_retrieval import RetrieveKnowledgeResponse
from app.crud.knowledge_retrieval import query_similar_knowledge_chunks
from app.services.knowledge_retrieval_service import KnowledgeRetrievalService
from app.tools.knowledge.tools import RetrieveKnowledgeArgs, register_knowledge_tools
from app.tools.registry import ToolRegistry


def _row(chunk_id: UUID, similarity: float, *, point_id: UUID | None = None):
    point_id = point_id or uuid4()
    return SimpleNamespace(
        KnowledgeChunk=SimpleNamespace(
            id=chunk_id,
            chunk_index=0,
            chunk_count=1,
            content="知识内容",
        ),
        KnowledgePoint=SimpleNamespace(id=point_id, title="知识点", full_title="课程/知识点"),
        Category=SimpleNamespace(id=uuid4(), title="课程"),
        distance=1 - similarity,
    )


def test_retrieve_args_validate_queries_top_k_and_optional_category():
    default_args = RetrieveKnowledgeArgs.model_validate({"queries": ["  什么是向量检索？  "]})
    assert default_args.queries == ["什么是向量检索？"]
    assert default_args.top_k == 5
    assert default_args.category is None

    category = uuid4()
    args = RetrieveKnowledgeArgs.model_validate({"queries": ["问题"], "category": str(category)})
    assert args.category == category

    for invalid in (
        {"queries": []},
        {"queries": [" " ]},
        {"queries": ["q"], "top_k": 0},
        {"queries": ["q"], "top_k": 11},
    ):
        with pytest.raises(ValidationError):
            RetrieveKnowledgeArgs.model_validate(invalid)


def test_retrieve_merges_multiple_queries_deduplicates_and_returns_top_k(monkeypatch):
    a, b, c = uuid4(), uuid4(), uuid4()
    rows_by_vector = {
        (1.0,): [_row(a, 0.8), _row(b, 0.6)],
        (2.0,): [_row(a, 0.9), _row(c, 0.7)],
    }

    async def embed_queries(self, queries):
        assert queries == ["问题一", "问题二"]
        return [[1.0], [2.0]]

    def query(db, vector, category, top_k):
        assert category is None
        assert top_k == 2
        return rows_by_vector[tuple(vector)]

    monkeypatch.setattr("app.services.knowledge_retrieval_service.EmbeddingsService.embed_queries", embed_queries)
    monkeypatch.setattr("app.services.knowledge_retrieval_service.query_similar_knowledge_chunks", query)

    result = __import__("asyncio").run(KnowledgeRetrievalService(object()).retrieve(["问题一", "问题二"], None, 2))
    assert [item.chunk_id for item in result.items] == [a, c]
    assert [item.similarity for item in result.items] == pytest.approx([0.9, 0.7])
    assert result.items[0].knowledge_point.full_title == "课程/知识点"
    assert result.items[0].category.title == "课程"
    assert RetrieveKnowledgeResponse.model_validate(result).items == result.items


def test_retrieve_keeps_negative_cosine_similarity_and_stable_ties(monkeypatch):
    ids = sorted([uuid4(), uuid4()], key=str)

    async def embed_queries(self, queries):
        return [[1.0]]

    def query(*args):
        return [_row(ids[1], -0.2), _row(ids[0], -0.2)]

    monkeypatch.setattr("app.services.knowledge_retrieval_service.EmbeddingsService.embed_queries", embed_queries)
    monkeypatch.setattr("app.services.knowledge_retrieval_service.query_similar_knowledge_chunks", query)
    result = __import__("asyncio").run(KnowledgeRetrievalService(object()).retrieve(["问题"], None, 5))
    assert [item.chunk_id for item in result.items] == ids
    assert [item.similarity for item in result.items] == pytest.approx([-0.2, -0.2])


def test_retrieve_tool_is_registered_and_executable_as_async_tool():
    registry = ToolRegistry()
    register_knowledge_tools(registry)
    spec = registry.get("retrieve_knowledge")
    assert spec is not None
    assert spec.args_schema is RetrieveKnowledgeArgs
    assert spec.permission.value == "read"
    assert "retrieve_knowledge" in {tool["function"]["name"] for tool in registry.to_openai_tools()}


def test_crud_filters_completed_vectors_and_optional_category():
    from sqlalchemy.dialects import postgresql

    class CapturingSession:
        statement = None

        def execute(self, statement):
            self.statement = statement
            return SimpleNamespace(all=lambda: [])

    session = CapturingSession()
    category = uuid4()
    query_similar_knowledge_chunks(session, [0.0] * 1024, category, 3)
    filtered_sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "embedding_status" in filtered_sql and "completed" in filtered_sql
    assert "embedding IS NOT NULL" in filtered_sql
    assert "categories.id =" in filtered_sql
    assert category in session.statement.compile(dialect=postgresql.dialect()).params.values()
    assert session.statement._limit_clause.value == 3

    query_similar_knowledge_chunks(session, [0.0] * 1024, None, 3)
    global_sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "categories.id =" not in global_sql.split("WHERE", 1)[1]


def test_retrieval_preserves_chunk_content_longer_than_2000_characters(monkeypatch):
    chunk_id = uuid4()
    long_content = "知识内容" * 700
    row = _row(chunk_id, 0.95)
    row.KnowledgeChunk.content = long_content

    async def embed_queries(self, queries):
        return [[1.0]]

    monkeypatch.setattr("app.services.knowledge_retrieval_service.EmbeddingsService.embed_queries", embed_queries)
    monkeypatch.setattr("app.services.knowledge_retrieval_service.query_similar_knowledge_chunks", lambda *args: [row])

    result = __import__("asyncio").run(
        KnowledgeRetrievalService(object()).retrieve(["问题"], None, 5)
    )
    assert result.items[0].content == long_content

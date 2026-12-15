from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.embedding_service import EmbeddingsService


def test_build_embedding_texts_uses_chunk_and_knowledge_context():
    chunk = SimpleNamespace(id="chunk-1", chapter_title="Loop", chunk_index=0, content="正文")
    point = SimpleNamespace(id="point-1", full_title="Python/异步编程")
    rows = EmbeddingsService.build_embedding_texts([(chunk, point)])
    assert rows == [{
        "id": "chunk-1",
        "text": "Python/异步编程\n\n章节：Loop\n\n正文",
        "metadata": {
            "knowledge_point_id": "point-1",
            "chapter_title": "Loop",
            "chunk_index": 0,
        },
    }]


def test_query_embedding_validation_rejects_wrong_dimension_and_non_finite_values():
    with pytest.raises(ValueError, match="维度"):
        EmbeddingsService._validate_embedding([0.0])
    with pytest.raises(ValueError, match="无效数值"):
        EmbeddingsService._validate_embedding([float("nan")] + [0.0] * 1023)

    EmbeddingsService._validate_embedding([0.0] * 1024)


@pytest.mark.asyncio
async def test_embed_chunks_reuses_batches_and_preserves_vector_order(monkeypatch):
    from app.services import embedding_service

    monkeypatch.setattr(embedding_service, "get_embedding_settings", lambda: SimpleNamespace(
        QWEN_API_KEY="test-key", QWEN_BASE_URL="https://example.invalid",
        QWEN_EMBEDDING_MODEL="test-model", QWEN_EMBEDDING_TIMEOUT_SECONDS=1,
    ))
    service = EmbeddingsService()

    async def create(*, model, input, dimensions, encoding_format):
        assert (model, dimensions, encoding_format) == ("test-model", 1024, "float")
        return SimpleNamespace(data=[
            SimpleNamespace(index=index, embedding=[float(text.splitlines()[-1])] * 1024)
            for index, text in reversed(list(enumerate(input)))
        ])

    provider = AsyncMock(side_effect=create)
    monkeypatch.setattr(service.client.embeddings, "create", provider)
    point = SimpleNamespace(id="point-1", full_title="分类/知识点")
    chunks = [SimpleNamespace(id=index, chapter_title="正文章节", chunk_index=index, content=str(index))
              for index in range(13)]

    await service.embed_chunks([(chunk, point) for chunk in chunks])

    assert [len(call.kwargs["input"]) for call in provider.await_args_list] == [10, 3]
    assert [chunk.embedding[0] for chunk in chunks] == list(range(13))
    assert all(chunk.embedding_status == "completed" and chunk.embedding_model == "test-model" for chunk in chunks)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_vector", [[0.125], [float("inf")] * 1024])
async def test_embed_chunks_validates_all_vectors_before_updating_rows(monkeypatch, bad_vector):
    from app.services import embedding_service

    monkeypatch.setattr(embedding_service, "get_embedding_settings", lambda: SimpleNamespace(
        QWEN_API_KEY="test-key", QWEN_BASE_URL="https://example.invalid",
        QWEN_EMBEDDING_MODEL="test-model", QWEN_EMBEDDING_TIMEOUT_SECONDS=1,
    ))
    service = EmbeddingsService()
    monkeypatch.setattr(service, "embeddings_batch", AsyncMock(return_value=[[0.125] * 1024, bad_vector]))
    point = SimpleNamespace(id="point-1", full_title="分类/知识点")
    chunks = [SimpleNamespace(id=index, chapter_title="正文章节", chunk_index=index, content="正文", embedding=None)
              for index in range(2)]

    with pytest.raises(ValueError, match="向量"):
        await service.embed_chunks([(chunk, point) for chunk in chunks])
    assert all(chunk.embedding is None for chunk in chunks)

from types import SimpleNamespace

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
    import pytest

    with pytest.raises(ValueError, match="维度"):
        EmbeddingsService._validate_embedding([0.0])
    with pytest.raises(ValueError, match="无效数值"):
        EmbeddingsService._validate_embedding([float("nan")] + [0.0] * 1023)

    EmbeddingsService._validate_embedding([0.0] * 1024)

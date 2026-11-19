from types import SimpleNamespace

from app.services.embedding_service import EmbeddingsService


def test_build_embedding_texts_uses_chunk_and_knowledge_context():
    chunk = SimpleNamespace(id="chunk-1", chapter_path=["Async", "Loop"], chapter_key="2", chunk_index=0, content="正文")
    point = SimpleNamespace(id="point-1", full_title="Python/异步编程")
    rows = EmbeddingsService.build_embedding_texts([(chunk, point)])
    assert rows == [{
        "id": "chunk-1",
        "text": "Python/异步编程\n\n章节：Async > Loop\n\n正文",
        "metadata": {
            "knowledge_point_id": "point-1",
            "chapter_key": "2",
            "chapter_path": ["Async", "Loop"],
            "chunk_index": 0,
        },
    }]

from uuid import UUID

from sqlalchemy.orm import Session

from app.crud.knowledge_retrieval import query_similar_knowledge_chunks
from app.schemas.knowledge_retrieval import (
    CategoryInfo,
    KnowledgePointInfo,
    RetrieveKnowledgeItem,
    RetrieveKnowledgeResponse,
)
from app.services.embedding_service import EmbeddingsService


class KnowledgeRetrievalService:
    def __init__(self, db: Session, user_id: UUID):
        self.db = db
        self.user_id = user_id

    async def retrieve(
        self,
        queries: list[str],
        category: UUID | None,
        top_k: int,
    ) -> RetrieveKnowledgeResponse:
        query_vectors = await EmbeddingsService().embed_queries(queries)
        best_chunks = {}

        for query_vector in query_vectors:
            rows = query_similar_knowledge_chunks(
                self.db, query_vector, self.user_id, category, top_k
            )
            for row in rows:
                chunk_id = row.KnowledgeChunk.id
                similarity = float(1 - row.distance)
                existing = best_chunks.get(chunk_id)

                if existing is None or similarity > existing["similarity"]:
                    best_chunks[chunk_id] = {
                        "chunk": row.KnowledgeChunk,
                        "knowledge_point": row.KnowledgePoint,
                        "category": row.Category,
                        "similarity": similarity,
                    }

        # 多个 Query 命中同一切片时保留最高相似度，并用 ID 保证并列排序稳定。
        ranked_chunks = sorted(
            best_chunks.values(),
            key=lambda item: (-item["similarity"], str(item["chunk"].id)),
        )[:top_k]

        return RetrieveKnowledgeResponse(
            items=[
                RetrieveKnowledgeItem(
                    chunk_id=item["chunk"].id,
                    chunk_index=item["chunk"].chunk_index,
                    chunk_count=item["chunk"].chunk_count,
                    similarity=item["similarity"],
                    content=item["chunk"].content,
                    knowledge_point=KnowledgePointInfo.model_validate(
                        item["knowledge_point"]
                    ),
                    category=CategoryInfo.model_validate(item["category"]),
                )
                for item in ranked_chunks
            ]
        )

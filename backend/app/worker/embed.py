import asyncio
import logging
import math
from datetime import datetime, timezone

from sqlalchemy import select

from app.crud.chunk_embedding import claim_next_batch, mark_failed, reset_stale
from app.models.knowledge import KnowledgeChunk, KnowledgePoint
from app.services.embedding_service import EmbeddingsService
from app.worker.base import run_worker

logger = logging.getLogger(__name__)
_embeddings = EmbeddingsService()


async def process_once(db) -> bool:
    claims = claim_next_batch(db, 10)
    if not claims:
        return False
    logger.info("领取 %d 条 Chunk 向量化任务", len(claims))
    try:
        rows = []
        active_claims = []
        for chunk_id, claim_id in claims:
            chunk = db.get(KnowledgeChunk, chunk_id)
            if chunk is None:
                continue
            point = db.get(KnowledgePoint, chunk.knowledge_point_id)
            if point is None:
                continue
            rows.append((chunk, point))
            active_claims.append((chunk_id, claim_id))
        payloads = EmbeddingsService.build_embedding_texts(rows)
        vectors = await _embeddings.embeddings_batch([row["text"] for row in payloads])
        if len(vectors) != len(active_claims):
            raise ValueError("Embedding API 返回的向量数量不匹配")
        if any(len(vec) != 1024 or not all(math.isfinite(x) for x in vec) for vec in vectors):
            raise ValueError("Embedding 向量维度或数值无效")
        for (chunk_id, claim_id), vector in zip(active_claims, vectors):
            chunk = db.execute(select(KnowledgeChunk).where(
                KnowledgeChunk.id == chunk_id,
                KnowledgeChunk.embedding_status == "embedding",
                KnowledgeChunk.embedding_claim_id == claim_id,
            ).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
            if chunk is None:
                continue
            chunk.embedding = vector
            chunk.embedding_model = _embeddings.settings.QWEN_EMBEDDING_MODEL
            chunk.embedding_status = "completed"
            chunk.embedding_error = None
            chunk.embedding_completed_at = datetime.now(timezone.utc)
            chunk.embedding_claim_id = None
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.exception("Chunk 向量化失败，将按重试策略处理")
        mark_failed(db, claims, str(exc))
    return True


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    asyncio.run(run_worker(process_once=process_once, reset_stale=reset_stale, idle_seconds=5.0))


if __name__ == "__main__":
    main()

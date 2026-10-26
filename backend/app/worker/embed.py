import asyncio
import logging

from app.crud.task import (
    claim_next_embed_batch,
    mark_tasks_completed,
    mark_tasks_failed,
    reset_stale_embed_tasks,
)
from app.services.embedding_service import EmbeddingsService
from app.worker.base import run_worker
from app.models.knowledge import KnowledgePoint
from app.exceptions import KnowAgentError

logger = logging.getLogger(__name__)
_embeddings = EmbeddingsService()  # 模块级复用，别每条任务重建 AsyncOpenAI


async def process_once(db) -> bool:
    tasks = claim_next_embed_batch(db, 10)
    if not tasks:
        return False
    task_ids = [t.id for t in tasks]
    logger.info("领取 %d 条向量化任务", len(tasks))
    try:
        # 任务行只有外键，需先拿到知识点才有 title/full_title/content
        points = [db.get(KnowledgePoint, t.knowledge_point_id) for t in tasks]
        rows = EmbeddingsService.build_embedding_texts(points)
        vectors = await _embeddings.embeddings_batch([r["text"] for r in rows])
        for point, vec in zip(points, vectors):
            point.embedding = vec
        db.commit()
    except KnowAgentError as e:
        if e.retryable:
            logger.warning("向量化失败，即将重试: %s", e)
        else:
            logger.error("向量化失败，不再重试: %s", e)
        mark_tasks_failed(db, task_ids, str(e))
    except Exception as e:
        logger.exception("向量化出现未预期异常，将重试: %s", e)
        mark_tasks_failed(db, task_ids, str(e))
    else:
        mark_tasks_completed(db, task_ids)
    return True


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    asyncio.run(run_worker(
        process_once=process_once,
        reset_stale=reset_stale_embed_tasks,
        idle_seconds=5.0,
        max_iterations=None,
    ))


if __name__ == "__main__":
    main()

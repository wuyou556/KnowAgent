from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeSource
from app.models.task import KnowledgeEmbeddingTask

MAX_RETRY = 3


# ─────────────────────────────────────────
# 解析阶段（文件级，状态机在 knowledge_sources 上）
# ─────────────────────────────────────────

def claim_next_source(db: Session) -> Optional[KnowledgeSource]:
    """领一个待解析的源文件：pending -> parsing。

    先在子查询里用 FOR UPDATE SKIP LOCKED 锁定一行 id，再按 id 更新，
    这样多个 worker 不会抢到同一行。只取回 id，再用 db.get() 拿 ORM 对象。
    """
    now = datetime.now(timezone.utc)
    locked_id = (
        select(KnowledgeSource.id)
        .where(KnowledgeSource.parse_status == "pending")
        .order_by(KnowledgeSource.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    stmt = (
        update(KnowledgeSource)
        .where(KnowledgeSource.id == locked_id)
        .values(parse_status="parsing", parse_started_at=now, updated_at=now)
        .returning(KnowledgeSource.id)
    )
    source_id = db.execute(stmt).scalar_one_or_none()
    db.commit()
    if source_id is None:
        return None
    return db.get(KnowledgeSource, source_id)


def save_parsed_result(db: Session, source_id, parsed_result: dict) -> None:
    """解析完成，存草稿并等待人工确认。"""
    db.execute(
        update(KnowledgeSource)
        .where(KnowledgeSource.id == source_id)
        .values(
            parse_status="awaiting_confirm",
            parsed_result=parsed_result,
            parse_error=None,
            updated_at=datetime.now(timezone.utc),
        )
    )
    db.commit()


def mark_source_failed(db: Session, source_id, error: str, retryable: bool = True) -> None:
    """解析失败：未超重试上限则退回 pending，否则终态 failed。"""
    now = datetime.now(timezone.utc)
    source = db.get(KnowledgeSource, source_id)
    if source is None:
        return
    if retryable and source.retry_count < MAX_RETRY:
        source.parse_status="pending"
        source.parse_started_at=None
        source.retry_count=source.retry_count + 1
        source.parse_error = error[:2000]
    else:
        source.parse_status="failed"
        source.parse_error = error[:2000]
    source.updated_at = now
    db.commit()


def reset_stale_sources(db: Session, timeout_minutes: int = 40) -> int:
    """卡在 parsing 超时的源文件：未超上限退回 pending，超限标 failed。返回重置数量。"""
    threshold = datetime.now(timezone.utc) - timedelta(minutes=timeout_minutes)
    now = datetime.now(timezone.utc)

    db.execute(
        update(KnowledgeSource)
        .where(
            KnowledgeSource.parse_status == "parsing",
            KnowledgeSource.parse_started_at < threshold,
            KnowledgeSource.retry_count >= MAX_RETRY,
        )
        .values(
            parse_status="failed",
            parse_error="解析超时，超过最大重试次数",
            updated_at=now,
        )
    )
    result = db.execute(
        update(KnowledgeSource)
        .where(
            KnowledgeSource.parse_status == "parsing",
            KnowledgeSource.parse_started_at < threshold,
            KnowledgeSource.retry_count < MAX_RETRY,
        )
        .values(
            parse_status="pending",
            parse_started_at=None,
            retry_count=KnowledgeSource.retry_count + 1,
            updated_at=now,
        )
    )
    db.commit()
    return result.rowcount


# ─────────────────────────────────────────
# 向量化阶段（知识点级，独立任务表）
# ─────────────────────────────────────────

def create_embed_task(db: Session, knowledge_point_id) -> KnowledgeEmbeddingTask:
    """为一个知识点创建向量化任务。不 commit，由调用方的事务边界统一提交。"""
    task = KnowledgeEmbeddingTask(
        knowledge_point_id=knowledge_point_id,
        status="pending_embedding",
    )
    db.add(task)
    db.flush()
    return task


def claim_next_embed_batch(db: Session, size: int = 10) -> list[KnowledgeEmbeddingTask]:
    """批量领取待向量化任务：pending_embedding -> embedding。

    一次锁定并更新最多 size 条，拿回的 id 列表再查成 ORM 对象，
    以便一次性喂给 EmbeddingsService.embeddings_batch。
    """
    now = datetime.now(timezone.utc)
    locked_ids = (
        select(KnowledgeEmbeddingTask.id)
        .where(KnowledgeEmbeddingTask.status == "pending_embedding")
        .order_by(KnowledgeEmbeddingTask.created_at)
        .limit(size)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    stmt = (
        update(KnowledgeEmbeddingTask)
        .where(KnowledgeEmbeddingTask.id.in_(locked_ids))
        .values(status="embedding", started_at=now)
        .returning(KnowledgeEmbeddingTask.id)
    )
    task_ids = list(db.execute(stmt).scalars())
    db.commit()
    if not task_ids:
        return []
    return list(
        db.execute(
            select(KnowledgeEmbeddingTask)
            .where(KnowledgeEmbeddingTask.id.in_(task_ids))
            .order_by(KnowledgeEmbeddingTask.created_at)
        ).scalars()
    )


def mark_tasks_completed(db: Session, task_ids: list) -> None:
    """批量标记向量化完成。"""
    if not task_ids:
        return
    db.execute(
        update(KnowledgeEmbeddingTask)
        .where(KnowledgeEmbeddingTask.id.in_(task_ids))
        .values(status="completed", completed_at=datetime.now(timezone.utc))
    )
    db.commit()


def mark_tasks_failed(db: Session, task_ids: list, error: str) -> None:
    """批量处理向量化失败：未超重试上限退回 pending_embedding，超限标 failed。"""
    if not task_ids:
        return
    now = datetime.now(timezone.utc)
    db.execute(
        update(KnowledgeEmbeddingTask)
        .where(
            KnowledgeEmbeddingTask.id.in_(task_ids),
            KnowledgeEmbeddingTask.retry_count >= MAX_RETRY,
        )
        .values(status="failed", error=error[:2000], completed_at=now)
    )
    db.execute(
        update(KnowledgeEmbeddingTask)
        .where(
            KnowledgeEmbeddingTask.id.in_(task_ids),
            KnowledgeEmbeddingTask.retry_count < MAX_RETRY,
        )
        .values(
            status="pending_embedding",
            error=error[:2000],
            started_at=None,
            retry_count=KnowledgeEmbeddingTask.retry_count + 1,
        )
    )
    db.commit()


def reset_stale_embed_tasks(db: Session, timeout_minutes: int = 30) -> int:
    """卡在 embedding 超时的任务：未超上限退回 pending_embedding，超限标 failed。"""
    threshold = datetime.now(timezone.utc) - timedelta(minutes=timeout_minutes)
    now = datetime.now(timezone.utc)

    db.execute(
        update(KnowledgeEmbeddingTask)
        .where(
            KnowledgeEmbeddingTask.status == "embedding",
            KnowledgeEmbeddingTask.started_at < threshold,
            KnowledgeEmbeddingTask.retry_count >= MAX_RETRY,
        )
        .values(status="failed", error="处理超时，超过最大重试次数", completed_at=now)
    )
    result = db.execute(
        update(KnowledgeEmbeddingTask)
        .where(
            KnowledgeEmbeddingTask.status == "embedding",
            KnowledgeEmbeddingTask.started_at < threshold,
            KnowledgeEmbeddingTask.retry_count < MAX_RETRY,
        )
        .values(
            status="pending_embedding",
            started_at=None,
            retry_count=KnowledgeEmbeddingTask.retry_count + 1,
        )
    )
    db.commit()
    return result.rowcount

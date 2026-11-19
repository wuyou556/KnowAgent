"""Concurrency-safe Chunk embedding queue."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeChunk

MAX_RETRY = 3


def claim_next_batch(db: Session, size: int = 10) -> list[tuple]:
    """Claim rows and return immutable (chunk id, claim id) ownership tokens."""
    now = datetime.now(timezone.utc)
    ids = list(db.execute(
        select(KnowledgeChunk.id)
        .where(KnowledgeChunk.embedding_status == "pending_embedding")
        .order_by(KnowledgeChunk.created_at, KnowledgeChunk.id)
        .limit(size).with_for_update(skip_locked=True)
    ).scalars())
    claims = []
    for chunk_id in ids:
        claim_id = uuid4()
        db.execute(update(KnowledgeChunk).where(KnowledgeChunk.id == chunk_id).values(
            embedding_status="embedding", embedding_started_at=now,
            embedding_completed_at=None, embedding_claim_id=claim_id,
        ))
        claims.append((chunk_id, claim_id))
    db.commit()
    return claims


def mark_failed(db: Session, claims: list[tuple], error: str) -> None:
    """Only the worker holding the current claim may change a chunk's state."""
    now = datetime.now(timezone.utc)
    for chunk_id, claim_id in claims:
        chunk = db.execute(select(KnowledgeChunk).where(
            KnowledgeChunk.id == chunk_id,
            KnowledgeChunk.embedding_status == "embedding",
            KnowledgeChunk.embedding_claim_id == claim_id,
        ).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
        if chunk is None:
            continue
        chunk.embedding_error = error[:2000]
        chunk.embedding_claim_id = None
        if chunk.embedding_retry_count >= MAX_RETRY:
            chunk.embedding_status = "failed"
            chunk.embedding_completed_at = now
        else:
            chunk.embedding_status = "pending_embedding"
            chunk.embedding_retry_count += 1
            chunk.embedding_started_at = None
    db.commit()


def reset_stale(db: Session, timeout_minutes: int = 30) -> int:
    threshold = datetime.now(timezone.utc) - timedelta(minutes=timeout_minutes)
    chunks = db.execute(select(KnowledgeChunk).where(
        KnowledgeChunk.embedding_status == "embedding",
        KnowledgeChunk.embedding_started_at < threshold,
    ).with_for_update(skip_locked=True)).scalars().all()
    now = datetime.now(timezone.utc)
    for chunk in chunks:
        chunk.embedding_claim_id = None
        chunk.embedding_error = "处理超时"
        if chunk.embedding_retry_count >= MAX_RETRY:
            chunk.embedding_status = "failed"
            chunk.embedding_completed_at = now
        else:
            chunk.embedding_status = "pending_embedding"
            chunk.embedding_started_at = None
            chunk.embedding_retry_count += 1
    db.commit()
    return len(chunks)

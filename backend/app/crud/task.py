from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeSource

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

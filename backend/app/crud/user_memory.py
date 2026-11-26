"""Queries used to build the compact user-memory context."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models.user_memory import UserMemory


def _execute_summary_query(db: Session, stmt: Select[Any]) -> list[Any]:
    """Execute a summary-only query and return lightweight row objects."""
    return list(db.execute(stmt).all())


def list_memory_summaries(db: Session, *, user_id, limit: int) -> list[Any]:
    """Load category and summary only, with one extra row for truncation detection."""
    if limit < 1:
        raise ValueError("limit 必须大于 0")

    stmt = (
        select(UserMemory.category, UserMemory.summary)
        .where(UserMemory.user_id == user_id)
        .order_by(UserMemory.category, UserMemory.created_at, UserMemory.id)
        .limit(limit + 1)
    )
    return _execute_summary_query(db, stmt)


def list_memory_summaries_by_category(
    db: Session,
    category: str,
    *,
    limit: int,
    user_id,
) -> list[Any]:
    """Load summaries for one category, with one extra row for truncation detection."""
    if limit < 1:
        raise ValueError("limit 必须大于 0")

    stmt = (
        select(UserMemory.summary)
        .where(UserMemory.category == category, UserMemory.user_id == user_id)
        .order_by(UserMemory.created_at, UserMemory.id)
        .limit(limit + 1)
    )
    return _execute_summary_query(db, stmt)

"""Read-only access to single-user habit-memory summaries."""

from __future__ import annotations

from typing import Final

from sqlalchemy.orm import Session

from app.crud.user_memory import (
    list_memory_summaries,
    list_memory_summaries_by_category,
)

# These are product-level categories, not user-provided values. Keep the order
# stable so the model receives a predictable context shape.
CATEGORY_LABELS: Final[dict[str, str]] = {
    "explanation_preference": "讲解偏好",
    "content_preference": "内容偏好",
    "interaction_preference": "交互偏好",
    "learning_habit": "学习习惯",
    "agent_usage_preference": "Agent 使用偏好",
}

MAX_CONTEXT_SUMMARIES: Final = 200
MAX_CATEGORY_SUMMARIES: Final = 60


class UserMemoryService:
    """Build compact memory context without loading full memory content."""

    def __init__(self, db: Session, user_id):
        self.db = db
        self.user_id = user_id

    def get_context(self) -> dict:
        """Return summaries grouped by the configured category order."""
        rows = list_memory_summaries(self.db, user_id=self.user_id, limit=MAX_CONTEXT_SUMMARIES)
        has_more = len(rows) > MAX_CONTEXT_SUMMARIES
        if has_more:
            rows = rows[:MAX_CONTEXT_SUMMARIES]

        grouped = {category: [] for category in CATEGORY_LABELS}
        for row in rows:
            # The database CHECK constraint guarantees this in normal operation.
            # Ignore unknown legacy rows rather than letting one bad row break the
            # entire context response.
            if row.category in grouped:
                grouped[row.category].append(row.summary)

        categories = [
            {
                "category": category,
                "label": label,
                "summaries": grouped[category],
            }
            for category, label in CATEGORY_LABELS.items()
            if grouped[category]
        ]

        return {
            "has_memories": bool(categories),
            "categories": categories,
            "has_more": has_more,
        }

    def get_context_category(self, category: str) -> dict:
        """Return summaries for one known category, without full content."""
        if category not in CATEGORY_LABELS:
            raise ValueError(f"未知的记忆类别: {category}")

        rows = list_memory_summaries_by_category(
            self.db,
            category,
            limit=MAX_CATEGORY_SUMMARIES,
            user_id=self.user_id,
        )
        has_more = len(rows) > MAX_CATEGORY_SUMMARIES
        if has_more:
            rows = rows[:MAX_CATEGORY_SUMMARIES]

        summaries = [row.summary for row in rows]
        return {
            "has_memories": bool(summaries),
            "summaries": summaries,
            "has_more": has_more,
        }

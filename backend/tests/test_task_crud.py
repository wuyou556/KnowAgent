"""crud/task.py 的重试分流测试：真数据库，不碰 LLM。

运行：
    python -m pytest tests/test_task_crud.py -v
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from uuid import uuid4

import pytest

from app.crud.task import MAX_RETRY, mark_source_failed
from app.database import SessionLocal
from app.models.knowledge import KnowledgeSource
from app.models.auth import User


@pytest.fixture
def db():
    session = SessionLocal()
    user = User(id=uuid4(), username=f"test_{uuid4().hex}", password_hash="test")
    session.add(user)
    session.commit()
    session.info["test_user_id"] = user.id
    try:
        yield session
    finally:
        session.rollback()
        saved_user = session.get(User, session.info["test_user_id"])
        if saved_user is not None:
            session.delete(saved_user)
            session.commit()
        session.close()


def make_source(db, retry_count: int = 0) -> KnowledgeSource:
    """插一条 parsing 状态的 source，测试结束删掉。content_hash 有 UNIQUE，用随机值。"""
    src = KnowledgeSource(
        user_id=db.info["test_user_id"],
        name="test.md",
        source_type="markdown",
        content_hash=uuid4().hex * 2,
        object_key="2026/10/15/test.md",
        file_size=123,
        parse_status="parsing",
        retry_count=retry_count,
    )
    db.add(src)
    db.commit()
    db.refresh(src)
    return src


@pytest.fixture
def cleanup(db):
    created = []

    def track(src):
        created.append(src)
        return src

    yield track

    for src in created:
        db.rollback()
        row = db.get(KnowledgeSource, src.id)
        if row is not None:
            db.delete(row)
    db.commit()


def test_non_retryable_failure_goes_terminal_immediately(db, cleanup):
    """文件丢了 / 编码错了：重试一万次也一样，不该烧三次 LLM 调用。"""
    src = cleanup(make_source(db, retry_count=0))

    mark_source_failed(db, src.id, "文件不存在: xxx.md", retryable=False)

    db.expire_all()
    saved = db.get(KnowledgeSource, src.id)
    assert saved.parse_status == "failed"
    assert saved.retry_count == 0          # 没被计数
    assert saved.parse_error == "文件不存在: xxx.md"


def test_retryable_failure_goes_back_to_pending(db, cleanup):
    """LLM 超时这类：退回 pending 等下一轮，计数加一。"""
    src = cleanup(make_source(db, retry_count=0))

    mark_source_failed(db, src.id, "LLM 调用失败", retryable=True)

    db.expire_all()
    saved = db.get(KnowledgeSource, src.id)
    assert saved.parse_status == "pending"
    assert saved.retry_count == 1
    assert saved.parse_started_at is None
    assert saved.parse_error == "LLM 调用失败"   # 重试中也留原因，前端能显示


def test_retryable_failure_over_limit_goes_terminal(db, cleanup):
    """重试次数用完：即使 retryable 也必须进终态，否则会无限循环。"""
    src = cleanup(make_source(db, retry_count=MAX_RETRY))

    mark_source_failed(db, src.id, "LLM 调用失败", retryable=True)

    db.expire_all()
    saved = db.get(KnowledgeSource, src.id)
    assert saved.parse_status == "failed"
    assert saved.parse_error is not None

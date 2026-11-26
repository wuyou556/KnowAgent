"""GET /api/v1/sources 上传记录分页测试：真数据库，不碰 LLM。

每条用例跑在一个外层事务里，开头清空 knowledge_sources，结束整体回滚——
total / 空列表这类断言需要干净的表，又不能动库里已有的真实数据。

运行：
    python -m pytest tests/test_source_list.py -v
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.database import engine, get_db
from app.main import app
from app.models.knowledge import KnowledgeSource
from app.models.auth import User
from app.api.v1.auth import get_current_user

ALL_STATUSES = ["pending", "parsing", "awaiting_confirm", "confirmed", "rejected", "failed"]
BASE_TIME = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def db():
    conn = engine.connect()
    outer = conn.begin()
    # create_savepoint：被测代码里的 commit 只提交 savepoint，外层事务仍可整体回滚
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    user = User(id=uuid4(), username=f"test_{uuid4().hex}", password_hash="test")
    session.add(user)
    session.flush()
    session.info["test_user"] = user
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        conn.close()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: db.info["test_user"]
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def make_source(db, name="test.md", status="pending", created_at=None) -> KnowledgeSource:
    src = KnowledgeSource(
        user_id=db.info["test_user"].id,
        name=name,
        source_type="markdown",
        content_hash=uuid4().hex * 2,
        object_key=f"2026/11/01/{uuid4().hex}.md",
        file_size=123,
        parse_status=status,
        parsed_result={"major_points": []} if status == "awaiting_confirm" else None,
        created_at=created_at or BASE_TIME,
    )
    db.add(src)
    db.flush()
    return src


def make_sources(db, n: int) -> list[KnowledgeSource]:
    """按时间递增造 n 条，第 i 条比第 i-1 条晚一分钟。"""
    return [
        make_source(db, name=f"doc{i}.md", created_at=BASE_TIME + timedelta(minutes=i))
        for i in range(n)
    ]


def fetch_ids(client, **params) -> list[str]:
    resp = client.get("/api/v1/sources", params=params)
    assert resp.status_code == 200
    return [item["source_id"] for item in resp.json()["items"]]


# ---------- 基本结构 ----------

def test_empty_table_returns_empty_items_with_page_info(client):
    resp = client.get("/api/v1/sources")

    assert resp.status_code == 200
    assert resp.json() == {"items": [], "total": 0, "page": 1, "page_size": 20}


def test_item_fields_match_source_and_exclude_large_fields(client, db):
    src = make_source(db, name="Python基础.md", status="awaiting_confirm")

    body = client.get("/api/v1/sources").json()

    assert body["items"] == [{
        "source_id": str(src.id),
        "filename": "Python基础.md",
        "status": "awaiting_confirm",
        "created_at": body["items"][0]["created_at"],
    }]
    assert datetime.fromisoformat(body["items"][0]["created_at"]) == BASE_TIME
    # 草稿 JSONB 不能出现在列表里
    assert "parsed_result" not in body["items"][0]


# ---------- 查询范围与排序 ----------

def test_all_statuses_are_listed(client, db):
    """上传记录页要看全部历史，不能只返回 confirmed。"""
    for i, status in enumerate(ALL_STATUSES):
        make_source(db, status=status, created_at=BASE_TIME + timedelta(minutes=i))

    body = client.get("/api/v1/sources").json()

    assert body["total"] == len(ALL_STATUSES)
    assert sorted(item["status"] for item in body["items"]) == sorted(ALL_STATUSES)


def test_newest_first(client, db):
    sources = make_sources(db, 3)

    ids = fetch_ids(client)

    assert ids == [str(s.id) for s in reversed(sources)]


# ---------- 分页 ----------

def test_pagination_splits_records_and_total_is_full_count(client, db):
    sources = make_sources(db, 5)
    expected = [str(s.id) for s in reversed(sources)]

    pages = [client.get("/api/v1/sources", params={"page": p, "page_size": 2}).json()
             for p in (1, 2, 3)]

    assert [len(p["items"]) for p in pages] == [2, 2, 1]
    assert all(p["total"] == 5 for p in pages)
    assert [p["page"] for p in pages] == [1, 2, 3]
    assert all(p["page_size"] == 2 for p in pages)
    assert [item["source_id"] for p in pages for item in p["items"]] == expected


def test_page_beyond_last_returns_empty_items_but_keeps_total(client, db):
    make_sources(db, 3)

    body = client.get("/api/v1/sources", params={"page": 5, "page_size": 2}).json()

    assert body["items"] == []
    assert body["total"] == 3


def test_same_created_at_pages_are_stable_without_duplicates(client, db):
    """created_at 撞车时靠 id 兜底排序，否则翻页可能重复 / 漏行。"""
    sources = [make_source(db, name=f"same{i}.md", created_at=BASE_TIME) for i in range(7)]

    first_pass = [i for p in (1, 2, 3) for i in fetch_ids(client, page=p, page_size=3)]
    second_pass = [i for p in (1, 2, 3) for i in fetch_ids(client, page=p, page_size=3)]

    assert len(first_pass) == 7
    assert len(set(first_pass)) == 7
    assert set(first_pass) == {str(s.id) for s in sources}
    assert first_pass == second_pass


# ---------- 参数校验 ----------

@pytest.mark.parametrize("page", [0, -1, "abc"])
def test_invalid_page_is_rejected(client, page):
    resp = client.get("/api/v1/sources", params={"page": page})

    assert resp.status_code == 422


@pytest.mark.parametrize("page_size", [0, -5, 101])
def test_out_of_range_page_size_is_rejected(client, page_size):
    resp = client.get("/api/v1/sources", params={"page_size": page_size})

    assert resp.status_code == 422


def test_max_page_size_is_accepted(client, db):
    make_sources(db, 2)

    resp = client.get("/api/v1/sources", params={"page_size": 100})

    assert resp.status_code == 200
    assert resp.json()["page_size"] == 100

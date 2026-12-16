"""ConversationService 单元测试：不连接数据库和真实 LLM。"""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

import app.services.conversation_service as module
from app.exceptions import ConflictError, NotFoundError
from app.services.conversation_service import ConversationService


def _session(session_id):
    now = datetime.now(timezone.utc)
    return SimpleNamespace(id=session_id, title="测试会话", created_at=now, updated_at=now)


def _message(session_id, turn_id, role, content):
    return SimpleNamespace(
        id=uuid4(), session_id=session_id, turn_id=turn_id, role=role,
        content=content, created_at=datetime.now(timezone.utc),
    )


def _db():
    return SimpleNamespace(
        commit=lambda: None, rollback=lambda: None, flush=lambda: None,
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="sqlite")),
    )


def test_user_message_is_committed_before_graph_events(monkeypatch):
    session_id, turn_id = uuid4(), uuid4()
    session = _session(session_id)
    db = _db()
    calls = []
    db.commit = lambda: calls.append("commit")
    monkeypatch.setattr(module, "get_agent_session", lambda db, value, user_id: session)
    monkeypatch.setattr(module, "get_turn_messages", lambda *args: [])
    def create_message(*args, **kwargs):
        calls.append(("message", kwargs["role"]))
        return _message(session_id, turn_id, "user", "问题")

    monkeypatch.setattr(module, "create_agent_message", create_message)
    monkeypatch.setattr(module, "touch_agent_session", lambda *args: calls.append("touch"))

    prepared = ConversationService(db, uuid4()).prepare_turn(session_id, turn_id, "问题")

    assert prepared.message == "问题"
    assert calls == [("message", "user"), "touch", "commit"]


def test_create_session_transaction_is_owned_by_service(monkeypatch):
    db = _db()
    calls = []
    session = _session(uuid4())
    db.commit = lambda: calls.append("commit")
    db.refresh = lambda item: calls.append(("refresh", item.id))
    monkeypatch.setattr(module, "create_agent_session", lambda *args: session)

    response = ConversationService(db, uuid4()).create_session("标题")

    assert response.session_id == session.id
    assert calls == ["commit", ("refresh", session.id)]


def test_missing_session_is_rejected_before_insert(monkeypatch):
    db = _db()
    monkeypatch.setattr(module, "get_agent_session", lambda *args: None)
    inserted = []
    monkeypatch.setattr(module, "create_agent_message", lambda *args, **kwargs: inserted.append(True))

    with pytest.raises(NotFoundError):
        ConversationService(db, uuid4()).prepare_turn(uuid4(), uuid4(), "问题")
    assert not inserted


def test_user_message_commit_failure_rolls_back_and_prevents_agent_start(monkeypatch):
    session_id = uuid4()
    db = _db()
    rolled_back = []
    db.commit = lambda: (_ for _ in ()).throw(RuntimeError("write failed"))
    db.rollback = lambda: rolled_back.append(True)
    monkeypatch.setattr(module, "get_agent_session", lambda *args: _session(session_id))
    monkeypatch.setattr(module, "get_turn_messages", lambda *args: [])
    monkeypatch.setattr(module, "create_agent_message", lambda *args, **kwargs: _message(session_id, uuid4(), "user", "问题"))
    monkeypatch.setattr(module, "touch_agent_session", lambda *args: None)

    with pytest.raises(RuntimeError, match="write failed"):
        ConversationService(db, uuid4()).prepare_turn(session_id, uuid4(), "问题")
    assert rolled_back == [True]


def test_completed_turn_is_replayed_without_graph_execution(monkeypatch):
    session_id, turn_id = uuid4(), uuid4()
    session = _session(session_id)
    assistant = _message(session_id, turn_id, "assistant", "已保存回答")
    monkeypatch.setattr(module, "get_agent_session", lambda *args: session)
    user = _message(session_id, turn_id, "user", "问题")
    monkeypatch.setattr(module, "get_turn_messages", lambda *args: [user, assistant])

    service = ConversationService(_db(), uuid4())
    prepared = service.prepare_turn(session_id, turn_id, "问题")
    events = asyncio.run(_collect(service.stream_turn(object(), prepared)))

    assert prepared.replay_response == "已保存回答"
    assert events == [
        {"type": "agent_started", "message_id": str(user.id)},
        {"type": "agent_completed", "final_response": "已保存回答"},
    ]


def test_incomplete_turn_requires_new_turn_id(monkeypatch):
    session_id, turn_id = uuid4(), uuid4()
    monkeypatch.setattr(module, "get_agent_session", lambda *args: _session(session_id))
    monkeypatch.setattr(module, "get_turn_messages", lambda *args: [_message(session_id, turn_id, "user", "问题")])

    with pytest.raises(ConflictError, match="尚未完成"):
        ConversationService(_db(), uuid4()).prepare_turn(session_id, turn_id, "问题")


def test_agent_error_keeps_user_message_and_does_not_insert_assistant(monkeypatch):
    session_id, turn_id = uuid4(), uuid4()
    db = _db()
    assistant_inserts = []
    monkeypatch.setattr(module, "get_agent_session", lambda *args: _session(session_id))
    monkeypatch.setattr(module, "stream_agent", _events([{"type": "agent_started"}, {"type": "agent_error", "message": "失败"}]))
    monkeypatch.setattr(module, "create_agent_message", lambda *args, **kwargs: assistant_inserts.append(kwargs["role"]))
    service = ConversationService(db, uuid4())

    events = asyncio.run(_collect(service.stream_turn(object(), module.PreparedTurn(session_id, turn_id, "问题"))))

    assert events[-1]["type"] == "agent_error"
    assert assistant_inserts == []


def test_assistant_is_saved_before_completed_event(monkeypatch):
    session_id, turn_id = uuid4(), uuid4()
    db = _db()
    calls = []
    db.commit = lambda: calls.append("commit")
    monkeypatch.setattr(module, "stream_agent", _events([
        {"type": "agent_started"},
        {"type": "agent_completed", "final_response": "完整回答"},
    ]))
    monkeypatch.setattr(module, "create_agent_message", lambda *args, **kwargs: calls.append(("message", kwargs["role"])))
    monkeypatch.setattr(module, "get_agent_session", lambda *args: _session(session_id))
    monkeypatch.setattr(module, "touch_agent_session", lambda *args: calls.append("touch"))

    events = asyncio.run(_collect(ConversationService(db, uuid4()).stream_turn(
        object(), module.PreparedTurn(session_id, turn_id, "问题"),
    )))

    assert events[-1]["type"] == "agent_completed"
    assert calls == [("message", "assistant"), "touch", "commit"]


def test_assistant_persistence_failure_replaces_completed_event(monkeypatch):
    session_id, turn_id = uuid4(), uuid4()
    db = _db()
    monkeypatch.setattr(module, "get_agent_session", lambda *args: _session(session_id))
    monkeypatch.setattr(module, "stream_agent", _events([
        {"type": "agent_completed", "final_response": "回答"},
    ]))
    monkeypatch.setattr(module, "create_agent_message", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("db down")))

    events = asyncio.run(_collect(ConversationService(db, uuid4()).stream_turn(
        object(), module.PreparedTurn(session_id, turn_id, "问题"),
    )))

    assert events == [{
        "type": "agent_error",
        "code": "MESSAGE_PERSISTENCE_ERROR",
        "message": "回答保存失败，请稍后重试",
    }]


def test_history_is_loaded_from_business_rows_with_metadata(monkeypatch):
    session_id, turn_id = uuid4(), uuid4()
    session = _session(session_id)
    rows = [
        _message(session_id, turn_id, "user", "问题"),
        _message(session_id, turn_id, "assistant", "完整 Markdown\n```py\nprint(1)\n```"),
    ]
    monkeypatch.setattr(module, "get_agent_session", lambda *args: session)
    monkeypatch.setattr(module, "list_agent_messages", lambda *args: {"items": rows, "has_more": False, "next_cursor": None})
    monkeypatch.setattr(ConversationService, "_history_drafts", lambda *args: {})
    result = ConversationService(_db(), uuid4()).get_history(session_id)
    assert result.session_id == session_id
    assert [item.role for item in result.messages] == ["user", "assistant"]
    assert result.messages[1].message_id == rows[1].id
    assert result.messages[1].turn_id == turn_id
    assert "```py" in result.messages[1].content


def test_session_list_maps_latest_preview_and_keeps_empty_sessions(monkeypatch):
    now = datetime.now(timezone.utc)
    populated = SimpleNamespace(
        id=uuid4(), title="Recent", created_at=now, updated_at=now,
        last_message_content="x" * 161, last_message_at=now,
    )
    empty = SimpleNamespace(
        id=uuid4(), title=None, created_at=now, updated_at=now,
        last_message_content=None, last_message_at=None,
    )
    monkeypatch.setattr(module, "list_agent_sessions_page", lambda db, page, page_size, user_id: ([populated, empty], 9))

    result = ConversationService(_db(), uuid4()).list_sessions(page=2, page_size=5)

    assert result.total == 9 and result.page == 2 and result.page_size == 5
    assert result.items[0].last_message_preview == "x" * 160 + "…"
    assert result.items[0].last_message_at == now
    assert result.items[1].last_message_preview is None
    assert result.items[1].last_message_at is None


async def _collect(events):
    return [event async for event in events]


def _events(values):
    async def generator(*args, **kwargs):
        for value in values:
            yield value
    return generator

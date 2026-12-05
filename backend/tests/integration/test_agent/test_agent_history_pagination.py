from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.crud.agent import InvalidHistoryCursor, list_agent_messages
from app.models.agent import AgentMessage, AgentSession
from app.models.auth import User


def test_history_cursor_pages_stable_when_timestamps_match():
    engine = create_engine('sqlite://')
    User.__table__.create(engine)
    AgentSession.__table__.create(engine)
    AgentMessage.__table__.create(engine)
    session_id, other_id, user_id = uuid4(), uuid4(), uuid4()
    timestamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with Session(engine) as db:
        db.add(User(id=user_id, username="test", password_hash="test"))
        db.flush()
        db.add_all([AgentSession(id=session_id, user_id=user_id), AgentSession(id=other_id, user_id=user_id)])
        db.flush()
        for i in range(1, 66):
            db.add(AgentMessage(id=UUID(int=(0xabcdef1234567890 << 64) + i), session_id=session_id, turn_id=uuid4(), role='user', content=str(i), created_at=timestamp))
        foreign_id = UUID(int=(0xabcdef1234567890 << 64) + 100)
        db.add(AgentMessage(id=foreign_id, session_id=other_id, turn_id=uuid4(), role='user', content='other', created_at=timestamp))
        db.commit()
        first = list_agent_messages(db, session_id, 30, None)
        second = list_agent_messages(db, session_id, 30, first['next_cursor'])
        third = list_agent_messages(db, session_id, 30, second['next_cursor'])
        assert [int(row.content) for row in first['items']] == list(range(36, 66))
        assert [int(row.content) for row in second['items']] == list(range(6, 36))
        assert [int(row.content) for row in third['items']] == list(range(1, 6))
        assert first['has_more'] and second['has_more']
        assert not third['has_more'] and third['next_cursor'] is None
        with pytest.raises(InvalidHistoryCursor):
            list_agent_messages(db, session_id, 30, foreign_id)


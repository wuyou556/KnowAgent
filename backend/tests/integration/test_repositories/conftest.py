"""为应用生命周期测试隔离后台任务存储。"""

from contextlib import nullcontext

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main
from app.database import Base
from app.models.agent import AgentMessage, AgentRun, AgentRunEvent, AgentSession, DocumentImportTask
from app.models.auth import User
from app.services.agent_runs import AgentRunManager


@pytest.fixture
def agent_run_runtime(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[User.__table__, AgentSession.__table__, AgentMessage.__table__,
                                            AgentRun.__table__, AgentRunEvent.__table__, DocumentImportTask.__table__])
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(main, "AgentRunManager", lambda graph: AgentRunManager(graph, sessions))
    monkeypatch.setattr(main, "agent_process_guard", nullcontext)
    try:
        yield
    finally:
        engine.dispose()

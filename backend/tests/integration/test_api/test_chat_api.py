"""Agent Chat API 验收：路由和 SSE 不连接真实数据库或 LLM。"""

import json
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph
from app.api.v1.chat import get_conversation_service, router
from app.exceptions import ConflictError, NotFoundError
from app.schemas.chat import HistoryResponse, SessionResponse
from app.services.conversation_service import PreparedTurn
from tests.integration.test_agent.agent_fakes import FailingFakeChatModel, make_llm


class FakeConversationService:
    def __init__(self, history=None):
        self.history = history

    def prepare_turn(self, session_id, turn_id, content):
        return PreparedTurn(session_id, turn_id, content)

    async def stream_turn(self, graph, prepared):
        from app.agent.service import stream_agent
        async for event in stream_agent(graph, str(prepared.session_id), prepared.message, UUID("00000000-0000-0000-0000-000000000001")):
            yield event

    def create_session(self, title):
        now = datetime.now(timezone.utc)
        return SessionResponse(session_id=uuid4(), title=title, created_at=now, updated_at=now)

    def get_history(self, session_id, limit=30, before_id=None):
        if self.history is not None:
            return self.history
        now = datetime.now(timezone.utc)
        return HistoryResponse(session_id=session_id, title=None, created_at=now, updated_at=now, messages=[], has_more=False, next_cursor=None)

    def list_sessions(self, page, page_size):
        from app.schemas.chat import AgentSessionListResponse
        return AgentSessionListResponse(items=[], total=0, page=page, page_size=page_size)


def _app_with_graph(graph=None, service=None):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_conversation_service] = lambda: service or FakeConversationService()
    if graph is not None:
        app.state.agent_graph = graph
    return app


def _sse_records(response):
    records, event = [], None
    for line in response.text.splitlines():
        if line.startswith("event: "):
            event = line[7:]
        elif line.startswith("data: "):
            records.append((event, json.loads(line[6:])))
            event = None
    return records


def _payload(session_id=None, message="你好"):
    return {"session_id": str(session_id or uuid4()), "turn_id": str(uuid4()), "message": message}


def test_create_session_returns_backend_generated_id():
    response = TestClient(_app_with_graph()).post("/api/v1/agent/sessions", json={"title": "Python 学习"})
    assert response.status_code == 201
    body = response.json()
    UUID(body["session_id"])
    assert body["title"] == "Python 学习"


def test_list_sessions_uses_pagination_and_returns_empty_page():
    client = TestClient(_app_with_graph())
    response = client.get("/api/v1/agent/sessions", params={"page": 3, "page_size": 50})
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "page": 3, "page_size": 50}


def test_list_sessions_rejects_out_of_range_pagination():
    client = TestClient(_app_with_graph())
    for params in [{"page": 0}, {"page_size": 0}, {"page_size": 101}]:
        assert client.get("/api/v1/agent/sessions", params=params).status_code == 422


def test_list_sessions_maps_database_failure_to_service_unavailable():
    from sqlalchemy.exc import OperationalError

    class BrokenService(FakeConversationService):
        def list_sessions(self, page, page_size):
            raise OperationalError("SELECT", {}, RuntimeError("db down"))

    response = TestClient(_app_with_graph(service=BrokenService())).get("/api/v1/agent/sessions")
    assert response.status_code == 503
    assert response.json()["error_code"] == "AGENT_SESSION_STORE_UNAVAILABLE"


def test_chat_returns_sse_events_for_post_request():
    graph = build_graph(make_llm([AIMessage(content="你好 世界")]))
    response = TestClient(_app_with_graph(graph)).post("/api/v1/agent/chat", json=_payload())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    records = _sse_records(response)
    assert records[0] == ("agent_started", {})
    assert records[-1] == ("agent_completed", {"final_response": "你好 世界"})


def test_chat_stages_attachment_for_requested_session():
    class AttachmentService(FakeConversationService):
        class knowledge:
            MAX_FILE_SIZE = 1024

        async def stage_attachment(self, session_id, filename, content):
            self.staged = (session_id, filename, content)
            return object()

        def prepare_turn(self, session_id, turn_id, content, attachment):
            assert attachment is not None
            return PreparedTurn(session_id, turn_id, content)

        async def stream_turn(self, graph, prepared):
            yield {"type": "agent_completed", "final_response": "完成"}

    service = AttachmentService()
    payload = _payload()
    response = TestClient(_app_with_graph(object(), service)).post(
        "/api/v1/agent/chat",
        data=payload,
        files={"file": ("测试.md", b"content", "text/markdown")},
    )

    assert response.status_code == 200
    assert service.staged == (UUID(payload["session_id"]), "测试.md", b"content")
    assert _sse_records(response)[-1] == ("agent_completed", {"final_response": "完成"})


def test_chat_accepts_attachment_without_message():
    class AttachmentService(FakeConversationService):
        class knowledge:
            MAX_FILE_SIZE = 1024

        async def stage_attachment(self, session_id, filename, content):
            return object()

        def prepare_turn(self, session_id, turn_id, content, attachment):
            self.content = content
            return PreparedTurn(session_id, turn_id, content)

        async def stream_turn(self, graph, prepared):
            yield {"type": "agent_completed", "final_response": "请问如何处理附件？"}

    service = AttachmentService()
    client = TestClient(_app_with_graph(object(), service))
    for message in (None, "", "   "):
        data = {"session_id": str(uuid4()), "turn_id": str(uuid4())}
        if message is not None:
            data["message"] = message
        response = client.post("/api/v1/agent/chat", data=data, files={"file": ("测试.md", b"content")})
        assert response.status_code == 200
        assert service.content == (message or "")


def test_chat_rejects_missing_or_blank_message_without_attachment():
    client = TestClient(_app_with_graph(object()))
    for message in (None, "", "   "):
        payload = {"session_id": str(uuid4()), "turn_id": str(uuid4())}
        if message is not None:
            payload["message"] = message
        assert client.post("/api/v1/agent/chat", json=payload).status_code == 422
        assert client.post("/api/v1/agent/chat", data=payload, files={"other": (None, "值")}).status_code == 422


def test_chat_uses_shared_graph_and_same_session_checkpoint():
    session_id = uuid4()
    llm = make_llm([AIMessage(content="第一轮"), AIMessage(content="第二轮")])
    graph = build_graph(llm, checkpointer=InMemorySaver())
    client = TestClient(_app_with_graph(graph))
    first = client.post("/api/v1/agent/chat", json=_payload(session_id, "问题一"))
    second = client.post("/api/v1/agent/chat", json=_payload(session_id, "问题二"))
    assert first.status_code == second.status_code == 200
    assert [m.content for m in llm.calls[1] if isinstance(m, (HumanMessage, AIMessage))] == ["问题一", "第一轮", "问题二"]


def test_chat_requires_turn_id_and_uuid_session():
    client = TestClient(_app_with_graph())
    assert client.post("/api/v1/agent/chat", json={"session_id": "not-uuid", "message": "问题"}).status_code == 422
    assert client.post("/api/v1/agent/chat", json={"session_id": str(uuid4()), "message": "问题"}).status_code == 422


def test_chat_returns_not_found_and_turn_conflict_before_sse():
    class MissingService(FakeConversationService):
        def prepare_turn(self, *args):
            raise NotFoundError("session missing")

    class ConflictService(FakeConversationService):
        def prepare_turn(self, *args):
            raise ConflictError("turn incomplete")

    graph = build_graph(make_llm([AIMessage(content="unused")]))
    missing = TestClient(_app_with_graph(graph, MissingService())).post("/api/v1/agent/chat", json=_payload())
    conflict = TestClient(_app_with_graph(graph, ConflictService())).post("/api/v1/agent/chat", json=_payload())
    assert missing.status_code == 404
    assert missing.json()["error_code"] == "AGENT_SESSION_NOT_FOUND"
    assert conflict.status_code == 409
    assert conflict.json()["error_code"] == "AGENT_TURN_CONFLICT"


def test_chat_does_not_leak_tool_arguments_or_raw_results():
    from pydantic import BaseModel
    from app.tools.registry import ToolRegistry
    from app.tools.schemas import ToolSpec

    class Args(BaseModel):
        secret: str

    registry = ToolRegistry()
    registry.register(ToolSpec(name="secret_tool", description="secret", args_schema=Args, executor=lambda args: "raw-secret-result", display_name="安全工具"))
    graph = build_graph(make_llm([
        AIMessage(content="", tool_calls=[{"name": "secret_tool", "args": {"secret": "raw-secret-arg"}, "id": "c1"}]),
        AIMessage(content="完成"),
    ]), registry)
    response = TestClient(_app_with_graph(graph)).post("/api/v1/agent/chat", json=_payload(message="执行"))
    assert response.status_code == 200
    assert "raw-secret-arg" not in response.text and "raw-secret-result" not in response.text
    assert ("tool_started", {"tool": "安全工具", "call_id": "c1"}) in _sse_records(response)


def test_history_reads_service_result_without_graph_execution():
    session_id = uuid4()
    now = datetime.now(timezone.utc)
    history = HistoryResponse(session_id=session_id, title="标题", created_at=now, updated_at=now, messages=[], has_more=False, next_cursor=None)
    response = TestClient(_app_with_graph(service=FakeConversationService(history))).get(f"/api/v1/agent/sessions/{session_id}/messages")
    assert response.status_code == 200
    assert response.json()["title"] == "标题"
    assert response.json()["messages"] == []


def test_history_returns_404_for_missing_session():
    class MissingHistory(FakeConversationService):
        def get_history(self, session_id, limit=30, before_id=None):
            raise NotFoundError("session missing")

    response = TestClient(_app_with_graph(service=MissingHistory())).get(f"/api/v1/agent/sessions/{uuid4()}/messages")
    assert response.status_code == 404
    assert response.json()["error_code"] == "AGENT_SESSION_NOT_FOUND"


def test_missing_graph_returns_service_unavailable():
    response = TestClient(_app_with_graph()).post("/api/v1/agent/chat", json=_payload())
    assert response.status_code == 503
    assert response.json()["error_code"] == "AGENT_UNAVAILABLE"


def test_agent_error_is_sent_as_sse_without_completion():
    graph = build_graph(FailingFakeChatModel(messages=iter([]), calls=[], bound_tools=[]))
    response = TestClient(_app_with_graph(graph)).post("/api/v1/agent/chat", json=_payload(message="失败"))
    records = _sse_records(response)
    assert records[-1][0] == "agent_error"
    assert not any(event == "agent_completed" for event, _ in records)


def test_unknown_custom_events_are_not_forwarded(monkeypatch):
    import app.agent.service as agent_service

    async def fake_stream(*args):
        yield {"type": "unknown", "args": "secret"}
        yield {"type": "tool_started", "tool": "工具", "call_id": "c1", "args": "secret"}
        yield {"type": "agent_completed", "final_response": "done", "raw_result": "secret"}

    monkeypatch.setattr(agent_service, "stream_agent", fake_stream)
    response = TestClient(_app_with_graph(object())).post("/api/v1/agent/chat", json=_payload(message="hi"))
    assert "secret" not in response.text
    assert _sse_records(response) == [("tool_started", {"tool": "工具", "call_id": "c1"}), ("agent_completed", {"final_response": "done"})]


def test_history_validates_limit_and_forwards_cursor():
    class RecordingHistory(FakeConversationService):
        def get_history(self, session_id, limit=30, before_id=None):
            self.args = (session_id, limit, before_id)
            return super().get_history(session_id, limit, before_id)

    session_id, cursor = uuid4(), uuid4()
    service = RecordingHistory()
    client = TestClient(_app_with_graph(service=service))
    assert client.get(f"/api/v1/agent/sessions/{session_id}/messages", params={"limit": 30, "before_id": str(cursor)}).status_code == 200
    assert service.args == (session_id, 30, cursor)
    assert client.get(f"/api/v1/agent/sessions/{session_id}/messages?limit=0").status_code == 422
    assert client.get(f"/api/v1/agent/sessions/{session_id}/messages?limit=101").status_code == 422


def test_history_invalid_cursor_is_client_error():
    from app.crud.agent import InvalidHistoryCursor

    class InvalidCursor(FakeConversationService):
        def get_history(self, session_id, limit=30, before_id=None):
            raise InvalidHistoryCursor()

    client = TestClient(_app_with_graph(service=InvalidCursor()))
    response = client.get(f"/api/v1/agent/sessions/{uuid4()}/messages", params={"before_id": str(uuid4())})
    assert response.status_code == 400
    assert response.json()['error_code'] == 'AGENT_HISTORY_INVALID_CURSOR'


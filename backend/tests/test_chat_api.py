"""Agent POST/SSE API 验收，不启动真实 LLM 或 PostgreSQL。"""

import asyncio
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph
from app.api.v1.chat import router
from tests.agent_fakes import FailingFakeChatModel, make_llm


def _app_with_graph(graph=None):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    if graph is not None:
        app.state.agent_graph = graph
    return app


def _sse_records(response):
    records = []
    event = None
    for line in response.text.splitlines():
        if line.startswith("event: "):
            event = line[7:]
        elif line.startswith("data: "):
            records.append((event, json.loads(line[6:])))
            event = None
    return records


def test_chat_returns_sse_events_for_post_request():
    graph = build_graph(make_llm([AIMessage(content="你好 世界")]))
    client = TestClient(_app_with_graph(graph))

    response = client.post("/api/v1/agent/chat", json={
        "session_id": "s1", "message": "你好",
    })

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    records = _sse_records(response)
    assert records[0] == ("agent_started", {})
    assert records[-1] == ("agent_completed", {"final_response": "你好 世界"})
    assert "你好 世界" == "".join(
        data["content"] for event, data in records if event == "message_delta"
    )


def test_chat_uses_shared_graph_and_same_session_checkpoint():
    llm = make_llm([AIMessage(content="第一轮"), AIMessage(content="第二轮")])
    graph = build_graph(llm, checkpointer=InMemorySaver())
    client = TestClient(_app_with_graph(graph))

    first = client.post("/api/v1/agent/chat", json={"session_id": "same", "message": "问题一"})
    second = client.post("/api/v1/agent/chat", json={"session_id": "same", "message": "问题二"})

    assert first.status_code == second.status_code == 200
    assert [message.content for message in llm.calls[1] if isinstance(message, (HumanMessage, AIMessage))] == [
        "问题一", "第一轮", "问题二",
    ]


def test_chat_does_not_leak_tool_arguments_or_raw_results():
    from pydantic import BaseModel
    from app.tools.registry import ToolRegistry
    from app.tools.schemas import ToolSpec

    class Args(BaseModel):
        secret: str

    registry = ToolRegistry()
    registry.register(ToolSpec(
        name="secret_tool", description="secret", args_schema=Args,
        executor=lambda args: "raw-secret-result",
        display_name="安全工具",
    ))
    graph = build_graph(make_llm([
        AIMessage(content="", tool_calls=[{
            "name": "secret_tool", "args": {"secret": "raw-secret-arg"}, "id": "c1",
        }]),
        AIMessage(content="完成"),
    ]), registry)
    client = TestClient(_app_with_graph(graph))

    response = client.post("/api/v1/agent/chat", json={"session_id": "s1", "message": "执行"})
    assert response.status_code == 200
    assert "raw-secret-arg" not in response.text
    assert "raw-secret-result" not in response.text
    records = _sse_records(response)
    assert ("tool_started", {"tool": "安全工具", "call_id": "c1"}) in records
    assert ("tool_completed", {"tool": "安全工具", "call_id": "c1", "ok": True}) in records
    assert records[-1] == ("agent_completed", {"final_response": "完成"})
    assert [event for event, _ in records].count("tool_completed") == 1


def test_missing_graph_returns_service_unavailable():
    client = TestClient(_app_with_graph())
    response = client.post("/api/v1/agent/chat", json={"session_id": "s1", "message": "你好"})

    assert response.status_code == 503
    assert response.json() == {
        "success": False,
        "error_code": "AGENT_UNAVAILABLE",
        "message": "Agent Graph 尚未初始化，请稍后重试",
    }


def test_invalid_payload_returns_422():
    client = TestClient(_app_with_graph())
    for payload in [
        {"session_id": "", "message": "ok"},
        {"session_id": "s1", "message": ""},
        {"session_id": "   ", "message": "ok"},
        {"session_id": "s1", "message": "  \n "},
        {"session_id": "s" * 256, "message": "ok"},
        {"session_id": "s1", "message": "x" * 8001},
        {"session_id": "s1"},
    ]:
        assert client.post("/api/v1/agent/chat", json=payload).status_code == 422


def test_agent_error_is_sent_as_sse_without_completion():
    graph = build_graph(FailingFakeChatModel(messages=iter([]), calls=[], bound_tools=[]))
    client = TestClient(_app_with_graph(graph))

    response = client.post("/api/v1/agent/chat", json={"session_id": "s1", "message": "失败"})
    records = _sse_records(response)
    assert response.status_code == 200
    assert records[-1][0] == "agent_error"
    assert not any(event == "agent_completed" for event, _ in records)
    assert records[-1][1] == {"code": "AGENT_ERROR", "message": "Agent 执行失败，请稍后重试"}



def test_main_router_registers_post_endpoint():
    from app.main import app

    assert any(route.path == "/api/v1/agent/chat" and "POST" in route.methods for route in app.routes)


def test_different_sessions_do_not_share_history():
    llm = make_llm([AIMessage(content="A回答"), AIMessage(content="B回答")])
    client = TestClient(_app_with_graph(build_graph(llm, checkpointer=InMemorySaver())))
    assert client.post("/api/v1/agent/chat", json={"session_id": "a", "message": "A问题"}).status_code == 200
    assert client.post("/api/v1/agent/chat", json={"session_id": "b", "message": "B问题"}).status_code == 200
    assert [m.content for m in llm.calls[1] if isinstance(m, HumanMessage)] == ["B问题"]


def test_unknown_custom_events_are_not_forwarded(monkeypatch):
    import app.api.v1.chat as module

    async def fake_stream(*args):
        yield {"type": "unknown", "args": "secret"}
        yield {"type": "tool_started", "tool": "工具", "call_id": "c1", "args": "secret"}
        yield {"type": "agent_completed", "final_response": "done", "raw_result": "secret"}

    monkeypatch.setattr(module, "stream_agent", fake_stream)
    client = TestClient(_app_with_graph(object()))
    response = client.post("/api/v1/agent/chat", json={"session_id": "s1", "message": "hi"})
    assert "secret" not in response.text
    assert _sse_records(response) == [
        ("tool_started", {"tool": "工具", "call_id": "c1"}),
        ("agent_completed", {"final_response": "done"}),
    ]


def test_disconnect_cancels_and_closes_upstream_generator(monkeypatch):
    import app.api.v1.chat as module

    async def run():
        started, closed, disconnected = asyncio.Event(), asyncio.Event(), asyncio.Event()
        sent = []

        async def fake_stream(*args):
            try:
                started.set()
                yield {"type": "agent_started"}
                await asyncio.Event().wait()
            finally:
                closed.set()

        monkeypatch.setattr(module, "stream_agent", fake_stream)
        app = _app_with_graph(object())
        body = json.dumps({"session_id": "s1", "message": "hi"}).encode()
        first = True

        async def receive():
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": body, "more_body": False}
            await disconnected.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)
            if message["type"] == "http.response.body" and message.get("body"):
                disconnected.set()

        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.0"},
            "http_version": "1.1", "method": "POST", "scheme": "http",
            "path": "/api/v1/agent/chat", "raw_path": b"/api/v1/agent/chat",
            "query_string": b"", "root_path": "", "client": ("test", 1),
            "server": ("test", 80), "headers": [(b"content-type", b"application/json")],
        }
        await asyncio.wait_for(app(scope, receive, send), timeout=3)
        assert started.is_set() and closed.is_set()
        assert not any(b"agent_completed" in message.get("body", b"") for message in sent)

    asyncio.run(run())

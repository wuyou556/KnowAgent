"""验证执行任务、事件订阅与检查点修复之间的边界。"""

import asyncio
import json
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy import select

from app.agent.service import repair_tool_history
from app.config.logging import application_logging
from app.api.v1.auth import get_current_user
from app.api.v1.chat import get_conversation_service
from app.exceptions import NotFoundError
from app.main import knowagent_error_handler
from app.models.agent import AgentMessage, AgentRun, AgentRunEvent, DocumentImportTask
from app.services.conversation_service import ConversationService
from app.workflows.knowledge_import import graph as import_workflow
from tests.integration.test_agent.test_chat_images import chat_data, checkpoint_config, setup_graph, tool_call


def decode_event(frame):
    packet = dict(line.split(": ", 1) for line in frame.splitlines() if line and not line.startswith(":"))
    return int(packet["id"]), packet["event"], json.loads(packet["data"])


@pytest.mark.asyncio
async def test_disconnect_during_import_replays_only_missing_events(chat_data, monkeypatch, tmp_path):
    data = chat_data
    disconnected = asyncio.Event()
    parsing = asyncio.Event()
    complete = asyncio.Event()
    live = []
    turn_id = uuid4()
    attachment = await data.conversation.stage_attachment(data.session_id, "编程笔记.md", b"# Python\n\n## Async\n\nContent")
    previous = data.conversation.prepare_turn(data.session_id, uuid4(), "先上传", attachment)

    async def parse(kind, filename, content):
        parsing.set()
        await complete.wait()
        return content.decode("utf-8")

    model, graph, saver = setup_graph(data, tool_call(
        "prepare_knowledge_draft", {"source_message_id": str(previous.message_id)}, "organize",
    ), AIMessage(content="草稿已就绪"), AIMessage(content="下一轮正常完成"))
    manager = data.api.state.agent_runs
    monkeypatch.setattr(import_workflow, "SessionLocal", manager.session_factory)
    monkeypatch.setattr(import_workflow, "get_storage_settings", lambda: SimpleNamespace(UPLOAD_DIR=str(data.root)))
    graph.document_import_graph = import_workflow.build_knowledge_import_graph(
        checkpointer=saver, document_parser=SimpleNamespace(parse=parse),
    )
    data.api.add_exception_handler(NotFoundError, knowagent_error_handler)
    payload = {"session_id": str(data.session_id), "turn_id": str(turn_id), "message": "整理笔记"}

    async def receive():
        await disconnected.wait()
        return {"type": "http.disconnect"}

    async def send(packet):
        if body := packet.get("body"):
            item = decode_event(body.decode())
            live.append(item)
            if item[1] == "tool_started":
                disconnected.set()

    async def exercise_run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=data.api), base_url="http://test") as client:
            started = await client.post("/agent/chat", json=payload)
            assert started.status_code == 202, started.text
            run_id = UUID(started.json()["run_id"])
            path = f"/agent/runs/{run_id}/events"
            scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "method": "GET",
                     "path": path, "headers": [], "query_string": b"", "scheme": "http", "root_path": ""}
            try:
                await asyncio.wait_for(data.api(scope, receive, send), 5)
                await asyncio.wait_for(parsing.wait(), 5)
                assert not manager.subscribers.get(run_id)
                assert [event[1] for event in live] == ["agent_started", "tool_started"]
                active = await client.get(f"/agent/sessions/{data.session_id}/run")
                assert active.json()["status"] == "running"
                repeated = await client.post("/agent/chat", json=payload)
                assert repeated.json()["run_id"] == str(run_id)
                blocked_turn = uuid4()
                blocked = await client.post("/agent/chat", json=payload | {"turn_id": str(blocked_turn)})
                assert blocked.status_code == 409
                assert data.db.scalar(select(AgentMessage).where(AgentMessage.turn_id == blocked_turn)) is None
                data.db.rollback()
                data.api.dependency_overrides[get_conversation_service] = lambda: ConversationService(data.db, data.other_user)
                assert (await client.get(path)).status_code == 404
            finally:
                data.api.dependency_overrides[get_conversation_service] = lambda: data.conversation
                complete.set()
                if manager.tasks:
                    await asyncio.wait_for(asyncio.gather(*manager.tasks), 5)
            replay = await client.get(path, params={"after_seq": live[-1][0]})
            tail = [decode_event(frame) for frame in replay.text.strip().split("\n\n")]
            assert [event[0] for event in live + tail] == list(range(1, len(live + tail) + 1))
            assert [event[1] for event in tail] == ["tool_completed", "message_delta", "agent_completed"]
            assert "Content" not in replay.text
            final_id = tail[-1][2]["message_id"]
            reply = await client.get(f"/agent/sessions/{data.session_id}/messages/{final_id}")
            assert reply.json()["content"] == "草稿已就绪"
            assert "Content" in reply.json()["draft"]["markdown"]
            assert (await client.get(path, params={"after_seq": tail[-1][0]})).text == ""
            assert [row.role for row in data.db.scalars(select(AgentMessage).where(AgentMessage.turn_id == turn_id))] == ["user", "assistant"]
            assert len(data.db.scalars(select(DocumentImportTask).where(DocumentImportTask.origin_run_id == run_id)).all()) == 1
            data.db.rollback()
            followup = await client.post("/agent/chat", json=payload | {"turn_id": str(uuid4()), "message": "继续"})
            assert "下一轮正常完成" in (await client.get(f"/agent/runs/{followup.json()['run_id']}/events")).text
        return run_id

    with application_logging(tmp_path):
        run_id = await exercise_run()
    logs = [json.loads(line) for line in (tmp_path / "app.log").read_text(encoding="utf-8").splitlines()]
    steps = [item for item in logs if item.get("run_id") == str(run_id) and item.get("event", "").startswith("agent.")]
    assert [item["event"] for item in steps] == ["agent.started", "agent.tool_started", "agent.tool_completed", "agent.finished"]
    assert steps[2]["ok"] is True
    assert steps[-1]["state"] == "succeeded"
    assert steps[-1]["duration_ms"] >= 0
    assert len(model.calls) == 3


@pytest.mark.asyncio
async def test_repair_drops_incomplete_group_and_restores_draft_in_place(chat_data):
    data = chat_data
    _, graph, _ = setup_graph(data)
    config = checkpoint_config(data)
    message_id, run_id = uuid4(), uuid4()
    source_id = uuid4()
    call = {"name": "prepare_knowledge_draft", "args": {"source_message_id": str(source_id)}, "id": "draft"}
    with data.api.state.agent_runs.session_factory() as db:
        db.add_all([
            AgentMessage(id=message_id, session_id=data.session_id, turn_id=uuid4(), role="user", content="整理笔记"),
            AgentMessage(id=source_id, session_id=data.session_id, turn_id=uuid4(), role="user", content="原件"),
        ])
        db.flush()
        db.add(AgentRun(id=run_id, session_id=data.session_id, turn_id=uuid4(), message_id=message_id, status="failed"))
        db.flush()
        db.add(DocumentImportTask(session_id=data.session_id, source_message_id=source_id, source_attachment_id=uuid4(),
                                  origin_run_id=run_id, origin_tool_call_id="draft", status="awaiting_review",
                                  draft_markdown="# 分类\n\n## 知识点", draft_revision=1))
        db.commit()
    await graph.aupdate_state(config, {"messages": [
        HumanMessage(content="第一问", id="old-user"),
        AIMessage(content="", id="partial", tool_calls=[
            {"name": "sample", "args": {}, "id": "one"}, {"name": "sample", "args": {}, "id": "two"},
        ]),
        ToolMessage(content="部分结果", id="partial-result", tool_call_id="one"),
        HumanMessage(content="整理笔记", id=str(message_id)),
        AIMessage(content="", id="recoverable", tool_calls=[call]),
        HumanMessage(content="后续消息", id="next-user"),
    ]}, as_node="post_process")
    await repair_tool_history(graph, config, lambda mid, tc: data.conversation._recover_draft_tool(data.session_id, mid, tc))
    snapshot = await graph.aget_state(config)
    messages = snapshot.values["messages"]
    assert [message.id for message in messages if not isinstance(message, ToolMessage)] == ["old-user", str(message_id), "recoverable", "next-user"]
    assert isinstance(messages[-2], ToolMessage) and messages[-2].tool_call_id == "draft"
    assert not snapshot.next


@pytest.mark.asyncio
async def test_slow_subscription_recovers_from_event_log(chat_data):
    data = chat_data
    _, _, _ = setup_graph(data)
    manager = data.api.state.agent_runs
    manager.queue_size = 1
    run_id = uuid4()
    with manager.session_factory() as db:
        db.add(AgentRun(id=run_id, session_id=data.session_id, turn_id=uuid4(), status="running"))
        db.commit()
    manager._event(run_id, "message_delta", {"content": "甲"})
    stream = manager.subscribe(run_id, 0)
    try:
        assert (await anext(stream)).seq == 1
        manager._event(run_id, "message_delta", {"content": "乙"})
        manager._event(run_id, "message_delta", {"content": "丙"})
        manager._event(run_id, "agent_completed", {}, state="succeeded")
        assert await anext(stream, None) is None
    finally:
        await stream.aclose()
    replay = [item async for item in manager.subscribe(run_id, 1, finished=True)]
    assert [(item.seq, item.payload.get("content")) for item in replay] == [(2, "乙"), (3, "丙"), (4, None)]
    assert replay[-1].type == "agent_completed"
    assert not manager.subscribers


def test_startup_recovery_releases_session_and_keeps_saved_draft(chat_data):
    data = chat_data
    setup_graph(data)
    manager = data.api.state.agent_runs
    run_id, ready_id, parsing_id = uuid4(), uuid4(), uuid4()
    source_id = data.conversation.prepare_turn(data.session_id, uuid4(), "笔记原件").message_id
    with manager.session_factory() as db:
        db.add(AgentRun(id=run_id, session_id=data.session_id, message_id=source_id, turn_id=uuid4(), status="running"))
        db.flush()
        db.add_all([
            DocumentImportTask(id=ready_id, session_id=data.session_id, source_message_id=source_id,
                               source_attachment_id=uuid4(), origin_run_id=run_id, origin_tool_call_id="ready",
                               status="awaiting_review", draft_markdown="# 分类\n\n## 知识点", draft_revision=1),
            DocumentImportTask(id=parsing_id, session_id=data.session_id, source_message_id=source_id,
                               source_attachment_id=uuid4(), origin_run_id=run_id, origin_tool_call_id="parsing",
                               status="parsing"),
        ])
        db.commit()
    manager.recover()
    manager.recover()
    with manager.session_factory() as db:
        assert db.get(AgentRun, run_id).status == "interrupted"
        assert db.get(DocumentImportTask, parsing_id).status == "failed"
        ready = db.get(DocumentImportTask, ready_id)
        assert ready.status == "awaiting_review" and ready.display_message_id == source_id
        event = db.scalars(select(AgentRunEvent).where(AgentRunEvent.run_id == run_id)).one()
        assert event.type == "agent_error" and event.payload["draft_task_id"] == str(ready_id)
        db.add(AgentRun(session_id=data.session_id, turn_id=uuid4(), status="queued"))
        db.commit()
        assert ConversationService(db, data.user_id).get_history_message(data.session_id, source_id).draft.task_id == ready_id


@pytest.mark.asyncio
async def test_failure_persistence_is_retried_without_rerunning_agent(chat_data, monkeypatch):
    setup_graph(chat_data)
    manager = chat_data.api.state.agent_runs
    run_id = uuid4()
    with manager.session_factory() as db:
        db.add(AgentRun(id=run_id, session_id=chat_data.session_id, turn_id=uuid4(), status="running"))
        db.commit()
    event = manager._event
    attempts = 0

    def write(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts <= 3:
            raise OSError("数据库短暂断开")
        return event(*args, **kwargs)

    monkeypatch.setattr(manager, "_event", write)
    await manager._fail(run_id, "failed", "AGENT_ERROR", "执行失败")
    assert attempts == 4
    with manager.session_factory() as db:
        assert db.get(AgentRun, run_id).status == "failed"
        assert db.scalars(select(AgentRunEvent).where(AgentRunEvent.run_id == run_id)).one().type == "agent_error"


@pytest.mark.asyncio
async def test_saved_draft_survives_main_agent_failure_and_later_turn(chat_data, monkeypatch):
    data = chat_data
    attachment = await data.conversation.stage_attachment(data.session_id, "笔记.md", b"# Python\n\n## Async\n\nContent")
    source = data.conversation.prepare_turn(data.session_id, uuid4(), "原件", attachment)
    model, graph, saver = setup_graph(data, tool_call(
        "prepare_knowledge_draft", {"source_message_id": str(source.message_id)}, "saved-draft",
    ))
    manager = data.api.state.agent_runs
    monkeypatch.setattr(import_workflow, "SessionLocal", manager.session_factory)
    monkeypatch.setattr(import_workflow, "get_storage_settings", lambda: SimpleNamespace(UPLOAD_DIR=str(data.root)))
    graph.document_import_graph = import_workflow.build_knowledge_import_graph(checkpointer=saver)
    data.api.state.document_import_graph = graph.document_import_graph
    monkeypatch.setitem(data.api.dependency_overrides, get_current_user, lambda: SimpleNamespace(id=data.user_id))
    turn_id = uuid4()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=data.api), base_url="http://test") as client:
        started = (await client.post("/agent/chat", json={
            "session_id": str(data.session_id), "turn_id": str(turn_id), "message": "整理笔记",
        })).json()
        events = await client.get(f"/agent/runs/{started['run_id']}/events")
        terminal = decode_event(events.text.strip().split("\n\n")[-1])
        assert terminal[1] == "agent_error"
        task_id = terminal[2]["draft_task_id"]
        history = (await client.get(f"/agent/sessions/{data.session_id}/messages")).json()
        message = next(item for item in history["messages"] if item["turn_id"] == str(turn_id))
        assert message["draft"]["task_id"] == task_id
        assert message["role"] == "user" and message["draft"]["status"] == "awaiting_review"
        model.messages = iter([AIMessage(content="后续回复")])
        later = await client.post("/agent/chat", json={
            "session_id": str(data.session_id), "turn_id": str(uuid4()), "message": "下一问",
        })
        assert "agent_completed" in (await client.get(f"/agent/runs/{later.json()['run_id']}/events")).text
        history = (await client.get(f"/agent/sessions/{data.session_id}/messages")).json()
        assert next(item for item in history["messages"] if item["message_id"] == started["message_id"])["draft"]["task_id"] == task_id
        draft = await client.get(f"/agent/sessions/{data.session_id}/import-tasks/{task_id}")
        assert draft.status_code == 200, draft.text
        assert draft.json()["draft"]["markdown"] == "# Python\n\n## Async\n\nContent\n"

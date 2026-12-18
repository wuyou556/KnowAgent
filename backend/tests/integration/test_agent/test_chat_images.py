"""验证聊天图文请求、历史图片选择与会话资源清理。"""

import json
import struct
import zlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agent.context import AgentContext
from app.services.agent_runs import AgentRunManager
from app.agent.graph import build_graph
from app.api.v1.chat import get_conversation_service, router
from app.config.base import get_database_settings
from app.crud.agent import acquire_agent_session_lock
from app.database import Base
from app.models.agent import AgentRun, AgentRunEvent, AgentMessage, AgentSession, ConversationSummaryProposal, DocumentImportTask
from app.models.auth import User
from app.services import document_import_application_service, knowledge_service
from app.services.conversation_service import ConversationService
from app.tools.knowledge import import_tools
from app.tools.registry import ToolRegistry
from tests.integration.test_agent.agent_fakes import make_llm


def png(width=1, height=1):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = (b"\x00" + b"\xff\x00\x00" * width) * height
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")


@pytest.fixture
def chat_data(tmp_path, monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine, tables=[AgentRun.__table__, AgentRunEvent.__table__, User.__table__, AgentSession.__table__, AgentMessage.__table__, ConversationSummaryProposal.__table__, DocumentImportTask.__table__])
    sessions = sessionmaker(bind=engine)
    user_id, other_user = uuid4(), uuid4()
    with sessions() as db:
        db.add_all([User(id=user_id, username="用户甲", password_hash="test"),
                    User(id=other_user, username="用户乙", password_hash="test")])
        db.commit()
    monkeypatch.setattr(knowledge_service, "get_storage_settings", lambda: SimpleNamespace(UPLOAD_DIR=str(tmp_path)))
    monkeypatch.setattr(import_tools, "get_storage_settings", lambda: SimpleNamespace(UPLOAD_DIR=str(tmp_path)))
    monkeypatch.setattr(import_tools, "SessionLocal", sessions)
    monkeypatch.setattr(document_import_application_service, "SessionLocal", sessions)
    with sessions() as db:
        conversation = ConversationService(db, user_id)
        session_id = conversation.create_session("图片会话").session_id
        other_session = conversation.create_session("另一会话").session_id
        api = FastAPI()
        api.include_router(router)
        api.dependency_overrides[get_conversation_service] = lambda: conversation
        yield SimpleNamespace(
            db=db, api=api, user_id=user_id, other_user=other_user, session_id=session_id,
            other_session=other_session, conversation=conversation, root=tmp_path,
        )
    engine.dispose()


def setup_graph(data, *responses):
    registry = ToolRegistry()
    import_tools.register_import_tools(registry)
    model = make_llm(list(responses))
    saver = InMemorySaver()
    graph = build_graph(model, registry=registry, checkpointer=saver)
    data.api.state.agent_graph = graph
    data.api.state.agent_runs = AgentRunManager(graph, sessionmaker(bind=data.db.get_bind()))
    data.api.state.agent_checkpointer = saver
    return model, graph, saver


def tool_call(name, args, call_id):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def checkpoint_config(data):
    return {"configurable": {"thread_id": f"{data.user_id}:{data.session_id}"}}


@pytest.mark.asyncio
async def test_upload_uses_image_message_for_main_model_and_tool_loop(chat_data):
    data = chat_data
    model, graph, _ = setup_graph(
        data, tool_call("list_import_attachments", {"source_type": "image"}, "list"), AIMessage(content="图中是红色"),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=data.api), base_url="http://test") as client:
        response = await client.post("/agent/chat", data={"session_id": str(data.session_id), "turn_id": str(uuid4()), "message": "这是什么颜色？"},
                                     files={"file": ("测试.png", png(), "image/png")})
        assert response.status_code == 202, response.text
        stream = await client.get(f"/agent/runs/{response.json()['run_id']}/events")
        assert "图中是红色" in stream.text and "agent_completed" in stream.text
        history = (await client.get(f"/agent/sessions/{data.session_id}/messages")).json()
        question = history["messages"][0]
        assert question["content_parts"][0] == {"type": "text", "text": "这是什么颜色？"}
        assert question["content_parts"][1]["type"] == "image"
        image_path = f"/agent/sessions/{data.session_id}/messages/{question['message_id']}/image"
        image = await client.get(image_path)
        assert image.content == png() and image.headers["content-type"] == "image/png"
    assert len(model.calls) == 2
    assert model.calls[1][:len(model.calls[0])] == model.calls[0]
    for call in model.calls:
        message = next(message for message in call if isinstance(message, HumanMessage))
        assert message.content[1]["image_url"]["url"].startswith("data:image/png;base64,")
    checkpoint = await graph.aget_state(checkpoint_config(data))
    assert "data:image/" not in repr(checkpoint.values)
    assert checkpoint.values["messages"][0].content == question["content_parts"]


@pytest.mark.asyncio
@pytest.mark.parametrize("filename, image, limit, expected", [
    ("宽图.png", png(8193), None, "8193 × 1 像素，最长边超过 8192 像素"),
    ("大图.png", png(2), 32, "图片文件大小超过上限 32 字节"),
])
async def test_oversize_upload_returns_reason_before_graph(chat_data, monkeypatch, filename, image, limit, expected):
    from app.services import chat_image

    data = chat_data
    model, _, _ = setup_graph(data)
    if limit is not None:
        monkeypatch.setattr(chat_image, "upload_limit", lambda: limit)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=data.api), base_url="http://test") as client:
        response = await client.post("/agent/chat", data={"session_id": str(data.session_id), "turn_id": str(uuid4())},
                                     files={"file": (filename, image, "image/png")})
    assert response.status_code == 400
    assert expected in response.json()["message"]
    assert model.calls == []
    assert data.db.scalars(select(AgentMessage)).all() == []
    assert list(data.root.iterdir()) == []


@pytest.mark.asyncio
async def test_history_tool_lists_images_and_sends_only_selected_image(chat_data):
    data = chat_data
    attachment = await data.conversation.stage_attachment(data.session_id, "截图.png", png())
    first = data.conversation.prepare_turn(data.session_id, uuid4(), "截图是关于图表的", attachment)
    model, graph, _ = setup_graph(
        data,
        tool_call("list_import_attachments", {"source_type": "image"}, "list"),
        tool_call("read_chat_image", {"source_message_id": str(first.message_id)}, "read"),
        AIMessage(content="图片已查看"),
    )
    turn = data.conversation.prepare_turn(data.session_id, uuid4(), "看看刚才那张图")
    events = [event async for event in data.conversation.stream_turn(graph, turn)]
    assert events[-1]["type"] == "agent_completed"
    listing = next(message for message in model.calls[1] if isinstance(message, ToolMessage))
    item, = json.loads(listing.text)["items"]
    assert (item["filename"], item["source_type"], item["message_preview"]) == ("截图.png", "image", "截图是关于图表的")
    assert "object_key" not in item
    visual_result = next(message for message in model.calls[2] if isinstance(message, ToolMessage) and message.tool_call_id == "read")
    assert visual_result.content[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "data:image/" not in repr((await graph.aget_state(checkpoint_config(data))).values)


@pytest.mark.asyncio
async def test_unavailable_history_image_stops_before_visual_invocation(chat_data):
    data = chat_data
    attachment = await data.conversation.stage_attachment(data.other_session, "隔离.png", png())
    source = data.conversation.prepare_turn(data.other_session, uuid4(), "", attachment)
    model, graph, _ = setup_graph(data, tool_call("read_chat_image", {"source_message_id": str(source.message_id)}, "read"))
    turn = data.conversation.prepare_turn(data.session_id, uuid4(), "看那张图")
    events = [event async for event in data.conversation.stream_turn(graph, turn)]
    assert events[-1] == {"type": "agent_error", "code": "AGENT_IMAGE_UNAVAILABLE", "message": "当前会话中找不到这张图片"}
    assert len(model.calls) == 1
    checkpoint = await graph.aget_state(checkpoint_config(data))
    assert checkpoint.values["messages"][-1].status == "error"
    assert checkpoint.values["messages"][-1].tool_call_id == "read"


@pytest.mark.asyncio
async def test_image_listing_pages_and_filters_by_owner_and_type(chat_data):
    data = chat_data
    attachment = await data.conversation.stage_attachment(data.session_id, "历史.png", png())
    data.conversation.prepare_turn(data.session_id, uuid4(), "", attachment)
    source = data.db.scalar(select(AgentMessage).where(AgentMessage.session_id == data.session_id))
    created_at = datetime.now(timezone.utc)
    for number in range(21):
        data.db.add(AgentMessage(
            session_id=data.session_id, turn_id=uuid4(), role="user", content="图片消息",
            created_at=created_at + timedelta(seconds=number),
            attachments=[source.attachments[0] | {"filename": f"候选{number}.png"}],
        ))
    data.db.commit()
    markdown = await data.conversation.stage_attachment(data.session_id, "笔记.md", b"# note")
    data.conversation.prepare_turn(data.session_id, uuid4(), "", markdown)
    context = AgentContext(data.user_id, data.session_id)
    all_images = import_tools.list_import_attachments(import_tools.ListImportAttachmentsArgs(source_type="image"), context)
    assert len(all_images["items"]) == 22 and not all_images["has_more"]
    first = import_tools.list_import_attachments(import_tools.ListImportAttachmentsArgs(source_type="image", page=1), context)
    second = import_tools.list_import_attachments(import_tools.ListImportAttachmentsArgs(source_type="image", page=first["next_page"]), AgentContext(data.user_id, data.session_id))
    assert len(first["items"]) == 20 and first["has_more"]
    assert [item["filename"] for item in second["items"]] == ["候选0.png", "历史.png"]
    assert second["next_page"] is None
    assert import_tools.list_import_attachments(import_tools.ListImportAttachmentsArgs(source_type="image"), AgentContext(data.other_user, data.session_id))["items"] == []


@pytest.mark.asyncio
async def test_delete_session_removes_attachments_and_checkpoints_only_for_owner(chat_data):
    data = chat_data
    _, graph, saver = setup_graph(data, AIMessage(content="看到了"))
    image = await data.conversation.stage_attachment(data.session_id, "图.png", png())
    turn = data.conversation.prepare_turn(data.session_id, uuid4(), "看图", image)
    assert [event async for event in data.conversation.stream_turn(graph, turn)][-1]["type"] == "agent_completed"
    other = await data.conversation.stage_attachment(data.other_session, "保留.md", b"# note")
    data.conversation.prepare_turn(data.other_session, uuid4(), "", other)
    task = DocumentImportTask(session_id=data.session_id, source_message_id=turn.message_id, source_attachment_id=image.attachment_id, status="awaiting_review")
    data.db.add(task)
    data.db.commit()
    import_config = {"configurable": {"thread_id": f"knowledge-import:{task.id}"}}
    await graph.aupdate_state(import_config, {"session_id": str(data.session_id), "messages": []}, as_node="load_context")
    assert await saver.aget_tuple(import_config) is not None
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=data.api), base_url="http://test") as client:
        path = f"/agent/sessions/{data.session_id}"
        data.api.dependency_overrides[get_conversation_service] = lambda: ConversationService(data.db, data.other_user)
        assert (await client.get(f"{path}/messages/{turn.message_id}/image")).status_code == 404
        assert (await client.delete(path)).status_code == 404
        assert (data.root / image.object_key).exists()
        data.api.dependency_overrides[get_conversation_service] = lambda: data.conversation
        assert (await client.delete(path)).status_code == 204
        assert (await client.get(f"{path}/messages")).status_code == 404
    assert not (data.root / image.object_key).parent.exists()
    assert (data.root / other.object_key).exists()
    assert data.db.scalars(select(DocumentImportTask)).all() == []
    assert data.db.scalars(select(AgentMessage).where(AgentMessage.session_id == data.session_id)).all() == []
    assert await saver.aget_tuple(checkpoint_config(data)) is None
    assert await saver.aget_tuple(import_config) is None


@pytest.mark.asyncio
async def test_failed_session_cleanup_can_be_retried(chat_data):
    data = chat_data
    _, _, saver = setup_graph(data)
    image = await data.conversation.stage_attachment(data.session_id, "原件.png", png())
    data.conversation.prepare_turn(data.session_id, uuid4(), "看图", image)
    original_delete = saver.adelete_thread
    delete_checkpoint = AsyncMock(side_effect=[OSError("暂时无法清理"), None])
    saver.adelete_thread = delete_checkpoint
    path = f"/agent/sessions/{data.session_id}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=data.api), base_url="http://test") as client:
        assert (await client.delete(path)).status_code == 503
        assert data.db.get(AgentSession, data.session_id).deleting
        assert (data.root / image.object_key).exists()
        assert (await client.get(f"{path}/messages")).status_code == 404
        assert (await client.delete(path)).status_code == 204
    saver.adelete_thread = original_delete
    assert delete_checkpoint.await_count == 2
    assert data.db.get(AgentSession, data.session_id) is None
    assert not (data.root / image.object_key).exists()


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_session_delete_rejects_running_turn_in_postgres(chat_data):
    root = create_engine(get_database_settings().DATABASE_URL)
    schema = "test_chat_images_" + uuid4().hex
    with root.begin() as db:
        db.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(get_database_settings().DATABASE_URL, connect_args={"options": f"-c search_path={schema}"})
    try:
        Base.metadata.create_all(engine, tables=[AgentRun.__table__, AgentRunEvent.__table__, User.__table__, AgentSession.__table__, AgentMessage.__table__, ConversationSummaryProposal.__table__, DocumentImportTask.__table__])
        user_id = uuid4()
        with sessionmaker(bind=engine)() as db:
            db.add(User(id=user_id, username="会话用户", password_hash="test"))
            db.commit()
            service = ConversationService(db, user_id)
            session_id = service.create_session("测试会话锁").session_id
            saver = InMemorySaver()
            api = chat_data.api
            api.state.agent_checkpointer = saver
            api.dependency_overrides[get_conversation_service] = lambda: service
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://test") as client:
                with sessionmaker(bind=engine)() as running:
                    assert acquire_agent_session_lock(running, session_id, shared=True)
                    response = await client.delete(f"/agent/sessions/{session_id}")
                    assert response.status_code == 409
                    assert not db.get(AgentSession, session_id).deleting
                assert (await client.delete(f"/agent/sessions/{session_id}")).status_code == 204
                assert db.get(AgentSession, session_id) is None
    finally:
        engine.dispose()
        with root.begin() as db:
            db.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        root.dispose()

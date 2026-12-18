"""验证文档导入启动、权限校验和检查点恢复。"""

import hashlib
import json
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.agent import AgentMessage, AgentSession, ConversationSummaryProposal, DocumentImportTask
from app.models.auth import User
from app.services.document_import_application_service import DocumentImportApplicationService
from app.services.conversation_service import AttachmentData, ConversationService, PreparedTurn
from app.exceptions import ConflictError
import app.services.conversation_service as conversation_module
from app.workflows.knowledge_import.graph import build_knowledge_import_graph
import app.workflows.knowledge_import.graph as graph_module
import app.services.document_import_application_service as service_module
from tests.integration.test_agent.agent_fakes import make_llm


@pytest.fixture
def setup_import(monkeypatch, tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[User.__table__, AgentSession.__table__, AgentMessage.__table__, ConversationSummaryProposal.__table__, DocumentImportTask.__table__])
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE categories (id UUID PRIMARY KEY, user_id UUID NOT NULL, title VARCHAR NOT NULL, created_at DATETIME, updated_at DATETIME)"))
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    user_id, session_id, message_id, attachment_id = uuid4(), uuid4(), uuid4(), uuid4()
    raw = b"# Python\n\n## Async\n\nContent"
    with sessions() as db:
        db.add(User(id=user_id, username="test", password_hash="hash"))
        db.add(AgentSession(id=session_id, user_id=user_id))
        db.add(AgentMessage(id=message_id, session_id=session_id, turn_id=uuid4(), role="user", content="问题", attachments=[{"attachment_id": str(attachment_id), "filename": "notes.md", "source_type": "markdown", "size": len(raw), "object_key": "notes.md", "content_hash": hashlib.sha256(raw).hexdigest()}]))
        db.commit()
    (tmp_path / "notes.md").write_bytes(raw)
    monkeypatch.setattr(graph_module, "SessionLocal", sessions)
    monkeypatch.setattr(service_module, "SessionLocal", sessions)
    monkeypatch.setattr(graph_module, "get_storage_settings", lambda: SimpleNamespace(UPLOAD_DIR=str(tmp_path)))
    serde = JsonPlusSerializer(allowed_msgpack_modules=None, pickle_fallback=False)
    saver = InMemorySaver(serde=serde)
    graph = build_knowledge_import_graph(checkpointer=saver)
    yield SimpleNamespace(graph=graph, sessions=sessions, user_id=user_id, session_id=session_id, message_id=message_id, path=tmp_path / "notes.md")
    engine.dispose()


def service(data, user_id=None, session_id=None):
    return DocumentImportApplicationService(data.graph, user_id or data.user_id, session_id or data.session_id)



def note_call(name, call_id, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


@pytest.mark.asyncio
async def test_start_interrupt_and_restore_checkpoint(setup_import):
    data = setup_import
    result = await service(data).start(data.message_id)
    assert result["status"] == "awaiting_review"
    assert result["draft"]["markdown"] == "# Python\n\n## Async\n\nContent\n"
    with data.sessions() as db:
        task = db.get(DocumentImportTask, result["task_id"])
        assert task.draft_markdown == result["draft"]["markdown"]
        assert task.draft_revision == 1 and task.status == "awaiting_review"
    config = {"configurable": {"thread_id": f"knowledge-import:{result['task_id']}"}}
    snapshot = await data.graph.aget_state(config)
    assert snapshot.next == ("review",)
    assert snapshot.values["input"]["source_message_id"] == str(data.message_id)
    data.path.unlink()
    resumed = await data.graph.ainvoke(Command(resume={"action": "continue"}), config)
    assert resumed["status"] == "awaiting_review"
    assert not (await data.graph.aget_state(config)).next


@pytest.mark.asyncio
@pytest.mark.parametrize("wrong_identity", ["user", "session", "message"])
async def test_start_rejects_inaccessible_message(setup_import, wrong_identity):
    data = setup_import
    user_id = uuid4() if wrong_identity == "user" else data.user_id
    session_id = uuid4() if wrong_identity == "session" else data.session_id
    message_id = uuid4() if wrong_identity == "message" else data.message_id
    result = await service(data, user_id, session_id).start(message_id)
    assert result["status"] == "failed"
    assert result["draft"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("raw, expected", [(b"  ", "附件内容为空"), (b"\xff", "附件不是有效的 UTF-8 Markdown 文件")])
async def test_invalid_content_does_not_reach_review(setup_import, raw, expected):
    data = setup_import
    data.path.write_bytes(raw)
    with data.sessions() as db:
        message = db.get(AgentMessage, data.message_id)
        item = dict(message.attachments[0], size=len(raw), content_hash=hashlib.sha256(raw).hexdigest())
        message.attachments = [item]
        db.commit()
    result = await service(data).start(data.message_id)
    assert result["status"] == "failed"
    assert result["error"] == expected


@pytest.mark.asyncio
async def test_missing_or_modified_file_is_technical_failure(setup_import):
    data = setup_import
    data.path.write_bytes("已修改".encode())
    with pytest.raises(RuntimeError, match="文档导入暂时不可用"):
        await service(data).start(data.message_id)
    data.path.unlink()
    with pytest.raises(RuntimeError, match="文档导入暂时不可用"):
        await service(data).start(data.message_id)


@pytest.mark.asyncio
async def test_non_markdown_and_message_without_attachment_are_rejected(setup_import):
    data = setup_import
    with data.sessions() as db:
        message = db.get(AgentMessage, data.message_id)
        message.attachments = [dict(message.attachments[0], filename="notes.txt")]
        db.commit()
    assert (await service(data).start(data.message_id))["status"] == "failed"
    with data.sessions() as db:
        message = db.get(AgentMessage, data.message_id)
        message.attachments = []
        db.commit()
    assert (await service(data).start(data.message_id))["status"] == "failed"


@pytest.mark.asyncio
async def test_assistant_message_is_not_an_attachment_source(setup_import):
    data = setup_import
    with data.sessions() as db:
        message = db.get(AgentMessage, data.message_id)
        message.role = "assistant"
        message.attachments = []
        db.commit()
    assert (await service(data).start(data.message_id))["status"] == "failed"


@pytest.mark.asyncio
async def test_each_start_reuses_active_task(setup_import):
    data = setup_import
    first = await service(data).start(data.message_id)
    second = await service(data).start(data.message_id)
    assert first["task_id"] == second["task_id"]
    assert first["status"] == second["status"] == "awaiting_review"


@pytest.mark.asyncio
async def test_edit_task_resumes_workflow_and_increments_revision(setup_import):
    data = setup_import
    result = await service(data).start(data.message_id)
    updated = await service(data).edit(result["task_id"], 1, "# 分类\n\n## 修改后")
    assert updated.draft.revision == 2
    assert updated.draft.markdown == "# 分类\n\n## 修改后"
    with pytest.raises(ConflictError):
        await service(data).edit(result["task_id"], 1, "旧内容")


@pytest.mark.asyncio
async def test_chat_draft_event_is_saved_on_task_and_restored_from_history(setup_import, monkeypatch):
    data = setup_import

    started = await service(data).start(data.message_id)

    async def events(*args, **kwargs):
        yield {
            "type": "draft_ready", "task_id": str(started["task_id"]),
            "source_message_id": str(data.message_id),
            "draft_markdown": started["draft"]["markdown"], "revision": 1,
        }
        yield {"type": "agent_completed", "final_response": "已生成草稿"}

    monkeypatch.setattr(conversation_module, "stream_agent", events)
    with data.sessions() as db:
        message = db.get(AgentMessage, data.message_id)
        source = message.attachments[0]
        attachment = AttachmentData(
            filename=source["filename"], size=source["size"], object_key=source["object_key"],
            content_hash=source["content_hash"], message_id=message.id,
            attachment_id=UUID(source["attachment_id"]),
        )
        prepared = PreparedTurn(data.session_id, message.turn_id, message.content, attachment, message_id=message.id)
        conversation = ConversationService(db, data.user_id)
        output = [event async for event in conversation.stream_turn(object(), prepared)]
        assert output[0]["type"] == "draft_ready"
        history = conversation.get_history(data.session_id)
        assistant = next(item for item in history.messages if item.role == "assistant")
        assert assistant.draft.markdown == started["draft"]["markdown"]
        task = db.query(DocumentImportTask).filter_by(display_message_id=assistant.message_id).one()
        assert task.source_attachment_id == attachment.attachment_id
        assert task.source_message_id == message.id


@pytest.mark.asyncio
async def test_confirm_and_cancel_resume_workflow(setup_import, monkeypatch):
    data = setup_import
    result = await service(data).start(data.message_id)
    from app.workflows.knowledge_import import graph as workflow_module

    writes = []
    class FakeKnowledgeService:
        def import_markdown(self, markdown):
            writes.append(markdown)

    monkeypatch.setattr(workflow_module, "KnowledgeImportService", lambda db, user_id: FakeKnowledgeService())
    confirmed = await service(data).confirm(result["task_id"], 1)
    assert confirmed.draft.status == "completed"
    assert confirmed.draft.confirmed_revision == 1
    repeated = await service(data).confirm(result["task_id"], 1)
    assert repeated.draft.status == "completed"
    assert len(writes) == 1

    assert data.path.exists()
    with data.sessions() as db:
        previous = db.get(AgentMessage, data.message_id)
        assert not previous.attachments[0].get("purged")
        new_id = uuid4()
        new_raw = b"# Another\n\n## Point"
        new_path = data.path.with_name("new.md")
        new_path.write_bytes(new_raw)
        db.add(AgentMessage(id=new_id, session_id=data.session_id, turn_id=uuid4(), role="user", content="重新上传",
                            attachments=[previous.attachments[0] | {"attachment_id": str(uuid4()), "purged": False,
                                "filename": new_path.name, "object_key": new_path.name, "size": len(new_raw),
                                "content_hash": hashlib.sha256(new_raw).hexdigest()}]))
        db.commit()
    config = service(data)._workflow_config(result["task_id"])
    assert not (await data.graph.aget_state(config)).values
    assert (await service(data).start(data.message_id))["task_id"] is None
    second = await service(data).start(new_id)
    cancelled = await service(data).cancel(second["task_id"])
    assert cancelled.status == "cancelled" and new_path.exists()
    assert (await service(data).cancel(second["task_id"])).status == "cancelled"


def test_service_requires_checkpointer():
    with pytest.raises(ValueError, match="检查点"):
        DocumentImportApplicationService(build_knowledge_import_graph(), uuid4(), uuid4())


@pytest.mark.asyncio
async def test_import_failure_can_be_edited_and_confirmed(setup_import, monkeypatch):
    data = setup_import
    result = await service(data).start(data.message_id)
    calls = []

    class Importer:
        def __init__(self, db, user_id):
            pass

        def import_markdown(self, markdown):
            calls.append(markdown)
            if len(calls) == 1:
                raise OSError("模拟存储故障")

        def cleanup(self):
            calls.append("清理")

    monkeypatch.setattr(graph_module, "KnowledgeImportService", Importer)
    failed = await service(data).confirm(result["task_id"], 1)
    assert failed.status == "failed"
    assert failed.draft.confirmed_revision is None
    edited = await service(data).edit(result["task_id"], 1, "# 分类\n\n## 新知识点")
    assert edited.status == "awaiting_review"
    assert edited.draft.revision == 2
    completed = await service(data).confirm(result["task_id"], 2)
    assert completed.status == "completed"
    assert completed.draft.confirmed_revision == 2
    assert calls[1] == "清理"


@pytest.mark.asyncio
async def test_failed_parse_can_be_retried(setup_import):
    data = setup_import
    data.path.write_bytes(b"  ")
    with data.sessions() as db:
        message = db.get(AgentMessage, data.message_id)
        message.attachments = [dict(message.attachments[0], size=2, content_hash=hashlib.sha256(b"  ").hexdigest())]
        db.commit()
    result = await service(data).start(data.message_id)
    assert result["status"] == "failed"
    retried = await service(data).retry(result["task_id"])
    assert retried.status == "failed"
    assert retried.error == "附件内容为空"


@pytest.mark.asyncio
async def test_other_user_cannot_resume_task(setup_import):
    data = setup_import
    result = await service(data).start(data.message_id)
    from app.exceptions import NotFoundError
    with pytest.raises(NotFoundError):
        await service(data, user_id=uuid4()).cancel(result["task_id"])


def test_attachment_lookup_is_scoped_to_the_session_owner(setup_import):
    from app.agent.context import ATTACHMENT_INLINE_LIMIT, AgentContext
    from app.tools.knowledge.import_tools import ListImportAttachmentsArgs, list_import_attachments

    data = setup_import
    other_session_id = uuid4()
    with data.sessions() as db:
        source = db.get(AgentMessage, data.message_id)
        db.add(AgentSession(id=other_session_id, user_id=data.user_id))
        db.add_all([
            AgentMessage(session_id=other_session_id, turn_id=uuid4(), role="user", content="另一会话", attachments=source.attachments),
            AgentMessage(session_id=data.session_id, turn_id=uuid4(), role="user", content="纯文本"),
            AgentMessage(session_id=data.session_id, turn_id=uuid4(), role="assistant", content="非法附件", attachments=source.attachments),
            AgentMessage(session_id=data.session_id, turn_id=uuid4(), role="user", content="大文件", attachments=[
                source.attachments[0] | {"filename": "large.md", "size": ATTACHMENT_INLINE_LIMIT},
            ]),
        ])
        db.commit()

    args = ListImportAttachmentsArgs()
    results = list_import_attachments(args, AgentContext(data.user_id, data.session_id))
    assert [(item["filename"], item["can_import"]) for item in results["items"]] == [("large.md", False), ("notes.md", True)]
    assert results["items"][1]["source_message_id"] == str(data.message_id)
    assert list_import_attachments(args, AgentContext(uuid4(), data.session_id))["items"] == []


@pytest.mark.asyncio
async def test_agent_tool_creates_resumable_import_task(setup_import):
    from app.agent.context import AgentContext
    from app.tools.knowledge.import_tools import PrepareKnowledgeDraftArgs, prepare_knowledge_draft

    data = setup_import
    context = AgentContext(
        user_id=data.user_id,
        session_id=data.session_id,
        document_import_graph=data.graph,
    )
    result = await prepare_knowledge_draft(PrepareKnowledgeDraftArgs(source_message_id=data.message_id), context)
    updated = await service(data).edit(UUID(result["task_id"]), result["revision"], "# 分类\n\n## 新知识点")
    assert updated.draft.revision == 2


@pytest.mark.asyncio
async def test_legacy_task_without_checkpoint_can_resume(setup_import):
    data = setup_import
    task_id = uuid4()
    with data.sessions() as db:
        message = db.get(AgentMessage, data.message_id)
        db.add(DocumentImportTask(
            id=task_id,
            session_id=data.session_id,
            source_message_id=data.message_id,
            source_attachment_id=UUID(message.attachments[0]["attachment_id"]),
            status="awaiting_review",
            draft_markdown="# 分类\n\n## 知识点",
            draft_revision=1,
        ))
        db.commit()
    updated = await service(data).edit(task_id, 1, "# 分类\n\n## 修改后")
    assert updated.draft.revision == 2

@pytest.mark.asyncio
async def test_import_http_confirms_only_the_saved_revision(setup_import, monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from app.api.v1.auth import get_current_user
    from app.main import allowed_origins, app

    data = setup_import
    task = await service(data).start(data.message_id)
    task_path = f"/api/v1/agent/sessions/{data.session_id}/import-tasks/{task['task_id']}"
    other_session_path = f"/api/v1/agent/sessions/{uuid4()}/import-tasks/{task['task_id']}"
    writes = []
    saved_markdown = "# 分类\n\n## 用户修改后的知识点"
    real_importer = graph_module.KnowledgeImportService

    def fake_importer(db, user_id):
        return SimpleNamespace(import_markdown=writes.append)

    monkeypatch.setattr(graph_module, "KnowledgeImportService", fake_importer)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: SimpleNamespace(id=data.user_id))
    monkeypatch.setattr(app.state, "document_import_graph", data.graph, raising=False)
    origin = next(iter(allowed_origins))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers={"Origin": origin}) as client:
        response = await client.get(task_path)
        assert response.status_code == 200
        assert response.json()["draft"]["revision"] == 1
        assert (await client.get(other_session_path)).status_code == 404

        # 草稿格式错误应带具体原因，并允许修改原草稿后继续确认。
        invalid = await client.patch(task_path, json={"revision": 1, "markdown": "## 缺少分类"})
        assert invalid.status_code == 200
        monkeypatch.setattr(graph_module, "KnowledgeImportService", real_importer)
        rejected = await client.post(f"{task_path}/confirm", json={"revision": 2})
        assert rejected.status_code == 409
        assert rejected.json()["message"] == "知识点缺少所属分类"
        monkeypatch.setattr(graph_module, "KnowledgeImportService", fake_importer)

        edited = await client.patch(task_path, json={"revision": 2, "markdown": saved_markdown})
        assert edited.status_code == 200
        assert edited.json()["draft"]["revision"] == 3
        assert (await client.post(f"{task_path}/confirm", json={"revision": 2})).status_code == 409
        assert not writes

        confirmed = await client.post(f"{task_path}/confirm", json={"revision": 3})
        assert confirmed.status_code == 200
        assert confirmed.json()["draft"]["status"] == "completed"
        assert confirmed.json()["draft"]["confirmed_revision"] == 3
        assert (await client.post(f"{task_path}/confirm", json={"revision": 3})).status_code == 200
        assert writes == [saved_markdown]


@pytest.mark.asyncio
async def test_retry_recovers_after_attachment_read_fails(setup_import):
    data = setup_import
    raw = data.path.read_bytes()
    data.path.unlink()
    importer = service(data)

    with pytest.raises(RuntimeError, match="文档导入暂时不可用"):
        await importer.start(data.message_id)
    with data.sessions() as db:
        task_id = db.query(DocumentImportTask.id).scalar()

    with pytest.raises(RuntimeError, match="文档导入暂时不可用"):
        await importer.retry(task_id)
    assert (await importer.get(task_id)).status == "failed"

    data.path.write_bytes(raw)
    retried = await importer.retry(task_id)
    assert retried.status == "awaiting_review"
    assert retried.draft.revision == 1
    assert retried.error is None


@pytest.mark.asyncio
@pytest.mark.parametrize("offset", [-1, 0, 1])
async def test_current_attachment_is_sent_to_model_by_size(setup_import, monkeypatch, tmp_path, offset):
    import json

    from langchain_core.messages import AIMessage, HumanMessage

    from app.agent.context import ATTACHMENT_INLINE_LIMIT
    from app.agent.graph import build_graph
    from app.services import knowledge_service
    from tests.integration.test_agent.agent_fakes import make_llm

    data = setup_import
    monkeypatch.setattr(knowledge_service, "get_storage_settings", lambda: SimpleNamespace(UPLOAD_DIR=str(tmp_path)))
    prefix = "# 小笔记\n".encode("utf-8")
    content = prefix + b"x" * (ATTACHMENT_INLINE_LIMIT + offset - len(prefix))
    saver = InMemorySaver()
    llm = make_llm([AIMessage(content="已收到附件")])
    graph = build_graph(llm, checkpointer=saver)
    with data.sessions() as db:
        conversation = ConversationService(db, data.user_id)
        attachment = await conversation.stage_attachment(data.session_id, "笔记.md", content)
        turn = conversation.prepare_turn(data.session_id, uuid4(), "", attachment)
        events = [event async for event in conversation.stream_turn(graph, turn)]
        assert events[-1]["type"] == "agent_completed"
        assert db.get(AgentMessage, turn.message_id).content == ""

    assert "附件正文暂不可用时，不要根据文件名推测正文" in llm.calls[0][0].content
    user = next(message for message in llm.calls[0] if isinstance(message, HumanMessage))
    payload = json.loads(user.text.split("当前附件：", 1)[1])
    expected = {"文件名": "笔记.md", "类型": "文本附件"}
    if offset < 0:
        expected["正文"] = content.decode("utf-8")
    else:
        expected["正文状态"] = "暂不可用"
    assert payload == expected
    config = {"configurable": {"thread_id": f"{data.user_id}:{data.session_id}"}}
    assert not any("小笔记" in message.text for message in (await graph.aget_state(config)).values["messages"])


@pytest.mark.asyncio
@pytest.mark.parametrize("keep_checkpoint", [False, True])
async def test_confirm_recovers_interrupted_legacy_import(setup_import, monkeypatch, keep_checkpoint):
    data = setup_import
    importer = service(data)
    started = await importer.start(data.message_id)
    task_id = started["task_id"]
    with data.sessions() as db:
        db.get(DocumentImportTask, task_id).status = "importing"
        db.commit()

    if keep_checkpoint:
        config = {"configurable": {"thread_id": f"knowledge-import:{task_id}"}}
        await data.graph.ainvoke(
            Command(resume={"action": "confirm", "revision": 1}),
            config,
            interrupt_before=["import_knowledge"],
        )
        assert (await data.graph.aget_state(config)).next == ("import_knowledge",)
    else:
        data.graph = build_knowledge_import_graph(checkpointer=InMemorySaver())
    writes = []
    monkeypatch.setattr(graph_module, "KnowledgeImportService", lambda db, user_id: SimpleNamespace(import_markdown=writes.append))
    with pytest.raises(ConflictError, match="草稿版本已变化"):
        await service(data).confirm(task_id, 2)
    result = await service(data).confirm(task_id, 1)
    assert result.status == "completed"
    assert writes == [started["draft"]["markdown"]]


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_organizer_tool_saves_multi_category_draft_and_confirmation_writes_it(monkeypatch, tmp_path):
    from asyncio import CancelledError, Event, create_task, wait_for
    from unittest.mock import AsyncMock

    from httpx import ASGITransport, AsyncClient

    from app.agent.graph import build_graph
    from app.api.v1.auth import get_current_user
    from app.config.base import get_database_settings
    from app.crud.knowledge_retrieval import query_similar_knowledge_chunks
    from app.main import allowed_origins, app
    from app.models.knowledge import Category, KnowledgeChunk, KnowledgePoint
    from app.services import embedding_service, knowledge_service
    from app.tools.knowledge.import_tools import register_import_tools
    from app.tools.registry import ToolRegistry

    engine = create_engine(get_database_settings().DATABASE_URL)
    schema = "test_note_organizer_" + uuid4().hex
    with engine.begin() as db:
        db.execute(text(f'CREATE SCHEMA "{schema}"'))
    test_engine = create_engine(get_database_settings().DATABASE_URL, connect_args={"options": f"-c search_path={schema},public"})
    try:
        Base.metadata.create_all(test_engine, tables=[
            User.__table__, AgentSession.__table__, AgentMessage.__table__, ConversationSummaryProposal.__table__, DocumentImportTask.__table__,
            Category.__table__, KnowledgePoint.__table__, KnowledgeChunk.__table__,
        ], checkfirst=False)
        sessions = sessionmaker(bind=test_engine, expire_on_commit=False)
        user_id, other_id, session_id, category_id = (uuid4() for _ in range(4))
        with sessions() as db:
            db.add_all([User(id=user_id, username="owner", password_hash="hash"), User(id=other_id, username="other", password_hash="hash")])
            db.flush()
            db.add_all([
                AgentSession(id=session_id, user_id=user_id),
                Category(id=category_id, user_id=user_id, title="编程"),
                Category(user_id=other_id, title="其他用户分类"),
            ])
            db.commit()
        def settings():
            return SimpleNamespace(UPLOAD_DIR=str(tmp_path))

        monkeypatch.setattr(graph_module, "SessionLocal", sessions)
        monkeypatch.setattr(service_module, "SessionLocal", sessions)
        monkeypatch.setattr(graph_module, "get_storage_settings", settings)
        monkeypatch.setattr(knowledge_service, "get_storage_settings", settings)
        retry_inputs = []
        embedding_started = Event()

        async def embed(texts):
            retry_inputs.append(texts)
            if len(retry_inputs) == 1:
                embedding_started.set()
                await Event().wait()
            if len(retry_inputs) == 2:
                raise TimeoutError("测试服务超时")
            return [[0.125] * 1024 for _ in texts]

        monkeypatch.setattr(embedding_service, "get_embedding_settings", lambda: SimpleNamespace(
            QWEN_API_KEY="test-key", QWEN_BASE_URL="https://example.invalid",
            QWEN_EMBEDDING_MODEL="test-model", QWEN_EMBEDDING_TIMEOUT_SECONDS=1,
        ))
        monkeypatch.setattr(embedding_service.EmbeddingsService, "embeddings_batch", AsyncMock(side_effect=embed))

        raw = "# 协程\n\n    async_code()\n\n````md\n```\n# 围栏里的标题\n```\n````\n\n2）索引原理\n\n索引正文\n\n## 运维片段\n\n运维正文\n"
        organize = make_llm([
            note_call("note_insert", "category", v=0, ops=[{"op": "category", "title": "数据库"}]),
            note_call("note_insert", "points", v=1, ops=[{"op": "point", "category": "n1"},
                                                          {"op": "point", "category": "c0"}]),
            note_call("note_update", "arrange", v=2, ops=[
                {"op": "point", "id": "p1", "heading": "b1", "category": "c1"},
                {"op": "move", "id": "b4", "through": "b5", "point": "p2"},
                {"op": "point", "id": "p2", "heading": "b4"},
                {"op": "move", "id": "b6", "through": "b7", "point": "p3"},
                {"op": "point", "id": "p3", "heading": "b6"},
            ]),
            AIMessage(content="完成"),
        ])
        checkpoint = InMemorySaver()
        import_graph = build_knowledge_import_graph(note_model_factory=lambda: organize, checkpointer=checkpoint)
        registry = ToolRegistry()
        register_import_tools(registry)
        with sessions() as db:
            conversation = ConversationService(db, user_id)
            attachment = await conversation.stage_attachment(session_id, "编程笔记.md", raw.encode("utf-8"))
            source = conversation.prepare_turn(session_id, uuid4(), "先上传笔记", attachment)
            newer = await conversation.stage_attachment(session_id, "其他笔记.md", b"# Other")
            conversation.prepare_turn(session_id, uuid4(), "再上传一份", newer)
            turn = conversation.prepare_turn(session_id, uuid4(), "整理之前那份编程笔记")
            main_model = make_llm([
                AIMessage(content="", tool_calls=[{
                    "name": "list_import_attachments", "args": {"filename": "编程笔记"}, "id": "find",
                }]),
                AIMessage(content="", tool_calls=[{
                    "name": "prepare_knowledge_draft",
                    "args": {"source_message_id": str(source.message_id)}, "id": "organize",
                }]),
                AIMessage(content="草稿已就绪"),
            ])
            agent = build_graph(main_model, registry, checkpointer=checkpoint)
            agent.document_import_graph = import_graph
            events = [event async for event in conversation.stream_turn(agent, turn)]
            draft_event = next(event for event in events if event["type"] == "draft_ready")
            assistant = next(item for item in conversation.get_history(session_id).messages if item.role == "assistant")
            assert assistant.draft.markdown == draft_event["draft_markdown"]
            assert assistant.turn_id == turn.turn_id
            task = db.get(DocumentImportTask, UUID(draft_event["task_id"]))
            assert task.source_message_id == source.message_id
            assert task.source_attachment_id == attachment.attachment_id
            assert db.query(KnowledgePoint).count() == 0
            assert db.query(Category).filter_by(user_id=user_id).count() == 1
        lookup = json.loads(next(message.content for message in main_model.calls[1] if getattr(message, "tool_call_id", None) == "find"))
        assert len(lookup["items"]) == 1
        assert lookup["items"][0]["source_message_id"] == str(source.message_id)
        assert set(lookup["items"][0]) == {
            "source_message_id", "filename", "size", "created_at", "can_import",
            "source_type", "message_preview", "original_available",
        }
        assert len(organize.calls) == 4
        assert {tool["function"]["name"] for tool in organize.bound_tools} == {
            "note_read", "note_insert", "note_delete", "note_update",
        }
        assert all(not name.startswith("note_") for name in registry.names())
        payload = json.loads(organize.calls[0][-1].content)
        assert payload["categories"]["categories"] == [["c0", "待定"], ["c1", "编程"]]
        assert any(item.get("id") == "b4" and item["text"] == "索引原理" for item in payload["catalog"]["items"])
        draft = draft_event["draft_markdown"]
        assert draft.index("# 编程") < draft.index("# 数据库") < draft.index("# 待定")
        assert "## 索引原理" in draft

        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: SimpleNamespace(id=user_id))
        monkeypatch.setattr(app.state, "document_import_graph", import_graph, raising=False)
        task_path = f"/api/v1/agent/sessions/{session_id}/import-tasks/{draft_event['task_id']}"
        origin = next(iter(allowed_origins))
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers={"Origin": origin}) as client:
            for revision, placeholder in enumerate(("未分组", "未命名知识点"), start=1):
                edited = await client.patch(task_path, json={
                    "revision": revision, "markdown": draft.replace("## 运维片段", f"## {placeholder}"),
                })
                assert edited.status_code == 200
                rejected = await client.post(f"{task_path}/confirm", json={"revision": revision + 1})
                assert rejected.status_code == 409
                assert rejected.json()["message"] == "请为「待定」分类下使用默认标题的知识点填写实际标题"
            edited = await client.patch(task_path, json={"revision": 3, "markdown": draft})
            assert edited.status_code == 200
            assert edited.json()["draft"]["revision"] == 4
            assert not retry_inputs
            saved_paths = {path for path in tmp_path.rglob("*") if path.is_file()}
            confirmation = create_task(DocumentImportApplicationService(import_graph, user_id, session_id).confirm(
                UUID(draft_event["task_id"]), 4,
            ))
            await wait_for(embedding_started.wait(), timeout=2)
            confirmation.cancel()
            with pytest.raises(CancelledError):
                await confirmation
            cancel_status = await client.get(task_path)
            assert cancel_status.json()["status"] == "awaiting_review"
            assert {path for path in tmp_path.rglob("*") if path.is_file()} == saved_paths

            failed = await client.post(f"{task_path}/confirm", json={"revision": 4})
            assert failed.status_code == 200
            assert failed.json()["draft"]["status"] == "failed"
            assert failed.json()["draft"]["confirmed_revision"] is None
            assert failed.json()["draft"]["markdown"] == draft
            assert {path for path in tmp_path.rglob("*") if path.is_file()} == saved_paths
            with sessions() as db:
                assert db.query(Category).filter_by(user_id=user_id).count() == 1
                assert db.query(KnowledgePoint).count() == db.query(KnowledgeChunk).count() == 0

            confirmed = await client.post(f"{task_path}/confirm", json={"revision": 4})
            assert confirmed.status_code == 200
            assert confirmed.json()["draft"]["status"] == "completed"
            repeated = await client.post(f"{task_path}/confirm", json={"revision": 4})
            assert repeated.json() == confirmed.json()
            assert len(retry_inputs) == 3
            assert retry_inputs[0] == retry_inputs[1] == retry_inputs[2]
            assert any("数据库/索引原理" in text for text in retry_inputs[2])

        with sessions() as db:
            points = {point.title: point for point in db.query(KnowledgePoint).filter_by(user_id=user_id)}
            assert set(points) == {"协程", "索引原理", "运维片段"}
            assert points["协程"].category_id == category_id
            assert points["索引原理"].full_title == "数据库/索引原理"
            assert points["运维片段"].full_title == "待定/运维片段"
            assert points["协程"].content.startswith("    async_code()\n")
            assert points["协程"].content_titles == []
            chunks = db.scalars(select(KnowledgeChunk)).all()
            assert {chunk.knowledge_point_id for chunk in chunks} == {point.id for point in points.values()}
            for chunk in chunks:
                assert chunk.embedding_status == "completed"
                assert chunk.embedding_model == "test-model"
                assert chunk.embedding_completed_at is not None
                assert list(chunk.embedding) == [0.125] * 1024
            hits = query_similar_knowledge_chunks(db, [0.125] * 1024, user_id, top_k=len(chunks))
            assert {hit[0].id for hit in hits} == {chunk.id for chunk in chunks}
            assert (tmp_path / points["协程"].object_key).read_text(encoding="utf-8") == points["协程"].content
    finally:
        test_engine.dispose()
        with engine.begin() as db:
            db.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


@pytest.mark.asyncio
async def test_note_tools_save_draft_for_review(setup_import):
    data = setup_import
    model = make_llm([
        note_call("note_read", "read", mode="blocks", ids=["b3"]),
        note_call("note_update", "edit", v=0, ops=[{"op": "point", "id": "p1", "heading": "b1"}]),
        AIMessage(content="完成"),
    ])
    data.graph = build_knowledge_import_graph(note_model_factory=lambda: model, checkpointer=InMemorySaver())
    result = await service(data).start(data.message_id)
    assert result["status"] == "awaiting_review"
    assert result["draft"]["markdown"] == "# 待定\n\n## Python\n\n### Async\n\nContent\n"
    assert json.loads(model.calls[1][-1].content)["blocks"][0]["text"] == "Content"
    assert json.loads(model.calls[2][-1].content) == {"v": 1, "ids": ["p1"]}
    with data.sessions() as db:
        saved = db.get(DocumentImportTask, result["task_id"])
        assert saved.draft_markdown == result["draft"]["markdown"]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["timeout", "protocol", "category", "no_tools"])
async def test_unusable_note_edits_fall_back_to_original_content(setup_import, failure):
    from unittest.mock import AsyncMock

    data = setup_import
    partial = note_call("note_update", "edit", v=0, ops=[{"op": "point", "id": "p1", "title": "部分修改"}])
    if failure == "timeout":
        invoke = AsyncMock(side_effect=[partial, TimeoutError()])
        model = SimpleNamespace(bind_tools=lambda _: SimpleNamespace(ainvoke=invoke))
    elif failure == "protocol":
        model = make_llm([partial, AIMessage(content="无效结束")])
    elif failure == "category":
        bad = note_call("note_update", "invalid", v=0, ops=[{"op": "point", "id": "p1", "category": "c999"}])
        model = make_llm([bad, AIMessage(content="完成")])
    else:
        model = SimpleNamespace()
    data.graph = build_knowledge_import_graph(llm=model, checkpointer=InMemorySaver())
    original = data.path.read_text(encoding="utf-8")
    result = await service(data).start(data.message_id)
    assert result["status"] == "awaiting_review"
    assert result["draft"]["markdown"] == "# 待定\n\n## 未命名知识点\n\n" + original.replace("## Async", "### Async").replace("# Python", "### Python") + "\n"
    assert data.path.read_text(encoding="utf-8") == original


@pytest.mark.asyncio
async def test_workflow_rejects_a_large_attachment_before_reading_or_calling_model(setup_import, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    from app.agent.context import ATTACHMENT_INLINE_LIMIT

    data = setup_import
    with data.sessions() as db:
        message = db.get(AgentMessage, data.message_id)
        message.attachments = [message.attachments[0] | {"size": ATTACHMENT_INLINE_LIMIT}]
        db.commit()

    read = AsyncMock()
    monkeypatch.setattr(graph_module.LocalFileStorage, "read", read)
    create_model = Mock()
    data.graph = build_knowledge_import_graph(model_factory=create_model, checkpointer=InMemorySaver())
    result = await service(data).start(data.message_id)
    assert result["status"] == "failed"
    assert result["error"] == "较大的文本附件暂不支持解析"
    read.assert_not_awaited()
    create_model.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("filename, raw, kind", [
    ("课件.pdf", b"%PDF-1.7", "pdf"), ("手写笔记.png", bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010800000000"
                                  "3a7e9b550000000a49444154789c636000000002000148afa4710000000049454e44ae426082"), "image"),
])
async def test_binary_attachment_reaches_parser_and_review(setup_import, monkeypatch, filename, raw, kind):
    from unittest.mock import AsyncMock
    from app.services import knowledge_service
    from app.workflows.knowledge_import.schemas.common import ImportSourceType

    data = setup_import
    monkeypatch.setattr(knowledge_service, "get_storage_settings", lambda: SimpleNamespace(UPLOAD_DIR=str(data.path.parent)))
    parse = AsyncMock(return_value="# 分类\n\n## 知识点\n\n说明 ![图注](https://example.invalid/asset.png)")
    data.graph = build_knowledge_import_graph(checkpointer=data.graph.checkpointer, document_parser=SimpleNamespace(parse=parse))
    with data.sessions() as db:
        conversation = ConversationService(db, data.user_id)
        attachment = await conversation.stage_attachment(data.session_id, filename, raw)
        assert attachment.model_text is None
        turn = conversation.prepare_turn(data.session_id, uuid4(), "请解析", attachment)
    listing = service(data).list_attachments(data.user_id, data.session_id, filename)
    assert listing["items"][0]["can_import"] is True
    result = await service(data).start(turn.message_id)
    parse.assert_awaited_once_with(ImportSourceType(kind), filename, raw)
    assert result["status"] == "awaiting_review"
    assert "图注" in result["draft"]["markdown"] and "asset.png" not in result["draft"]["markdown"]
    assert (data.path.parent / attachment.object_key).exists()
    await service(data).cancel(result["task_id"])
    assert (data.path.parent / attachment.object_key).exists()


@pytest.mark.asyncio
async def test_failed_original_remains_retryable_while_session_exists(setup_import):
    from datetime import datetime, timedelta, timezone

    data = setup_import
    original = data.path.read_bytes()
    data.path.write_bytes(b"corrupted")
    with pytest.raises(RuntimeError):
        await service(data).start(data.message_id)
    with data.sessions() as db:
        task = db.scalar(select(DocumentImportTask).where(DocumentImportTask.source_message_id == data.message_id))
        task_id = task.id
        assert data.path.exists()
        task.updated_at = datetime.now(timezone.utc) - timedelta(days=8)
        db.commit()
    data.path.write_bytes(original)
    result = await service(data).retry(task_id)
    assert result.status == "awaiting_review"
    assert data.path.exists()

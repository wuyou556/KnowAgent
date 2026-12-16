"""验证总结快照、用户授权和会话来源的导入流程。"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agent.graph import build_graph
from app.api.v1.chat import get_document_import_service, router
from app.crud.agent import create_agent_message
from app.database import Base
from app.exceptions import NotFoundError
from app.models.agent import AgentMessage, AgentSession, ConversationSummaryProposal, DocumentImportTask
from app.models.auth import User
from app.services.conversation_service import ConversationService
from app.services.document_import_application_service import DocumentImportApplicationService
from app.tools.knowledge.summary_tools import SUMMARY_TOOL, register_summary_tool
from app.tools.registry import ToolRegistry
from app.workflows.knowledge_import.graph import build_knowledge_import_graph
from tests.integration.test_agent.agent_fakes import make_llm


@pytest.fixture
def summary_environment(monkeypatch):
    from app.services import document_import_application_service as service_module
    from app.workflows.knowledge_import import graph as import_module

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[
        User.__table__, AgentSession.__table__, AgentMessage.__table__,
        ConversationSummaryProposal.__table__, DocumentImportTask.__table__,
    ])
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE categories (id UUID PRIMARY KEY, user_id UUID NOT NULL, title VARCHAR NOT NULL)"))
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    user_id, session_id, other_session_id = uuid4(), uuid4(), uuid4()
    with sessions() as db:
        db.add(User(id=user_id, username="owner", password_hash="hash"))
        db.add_all([AgentSession(id=session_id, user_id=user_id), AgentSession(id=other_session_id, user_id=user_id)])
        db.commit()
    monkeypatch.setattr(service_module, "SessionLocal", sessions)
    monkeypatch.setattr(import_module, "SessionLocal", sessions)
    yield SimpleNamespace(sessions=sessions, user_id=user_id, session_id=session_id,
                          other_session_id=other_session_id, import_module=import_module)
    engine.dispose()


def seed_turn(db, session_id, question, answer, *, with_attachment=False):
    turn_id = uuid4()
    first = create_agent_message(
        db, session_id=session_id, turn_id=turn_id, role="user", content=question,
        attachments=[{"object_key": "附件机密路径", "filename": "附件机密名.pdf"}] if with_attachment else [],
        content_parts=[{"type": "text", "text": "图文块机密"}] if with_attachment else None,
    )
    second = create_agent_message(db, session_id=session_id, turn_id=turn_id, role="assistant", content=answer)
    db.commit()
    return first.id, second.id


def tool_call():
    return AIMessage(content="", tool_calls=[{"name": SUMMARY_TOOL, "args": {}, "id": str(uuid4())}])


async def summarize(conversation, session_id, response):
    registry = ToolRegistry()
    register_summary_tool(registry)
    model = make_llm([tool_call(), AIMessage(content=response)])
    graph = build_graph(model, registry, checkpointer=InMemorySaver())
    turn = conversation.prepare_turn(session_id, uuid4(), "请总结当前对话")
    events = [event async for event in conversation.stream_turn(graph, turn)]
    return turn, model, graph, events


@pytest.mark.asyncio
async def test_summary_proposal_freezes_text_and_reuses_draft_review(summary_environment, monkeypatch):
    data = summary_environment
    markdown = "# 数据库\n\n## 创建索引\n\n先查看执行计划。"
    organize = AsyncMock(side_effect=[AIMessage(content="格式错误"), AIMessage(content=markdown)])
    import_graph = build_knowledge_import_graph(llm=SimpleNamespace(ainvoke=organize), checkpointer=InMemorySaver())
    imports = DocumentImportApplicationService(import_graph, data.user_id, data.session_id)
    importer = Mock()
    chunk = object()
    importer.import_markdown.return_value = [chunk]
    embed = AsyncMock(side_effect=[RuntimeError("向量模型不可用"), None])
    monkeypatch.setattr(data.import_module, "KnowledgeImportService", lambda *args: importer)
    monkeypatch.setattr(data.import_module, "EmbeddingsService", lambda: SimpleNamespace(embed_chunks=embed))

    with data.sessions() as db:
        conversation = ConversationService(db, data.user_id)
        question_id, answer_id = seed_turn(db, data.session_id, "如何检查索引？", "先查看执行计划。", with_attachment=True)
        seed_turn(db, data.session_id, "", "", with_attachment=True)
        seed_turn(db, data.other_session_id, "另一会话的问题", "另一会话的答案")
        turn, model, graph, events = await summarize(conversation, data.session_id, "总结：查看执行计划。")
        assert events[-1]["type"] == "agent_completed", events
        assert "整理成知识草稿吗" in events[-1]["final_response"]
        event = next(event for event in events if event["type"] == "summary_proposal")
        assert not any(item["type"] == "summary_batch" for item in events)
        proposal_id = UUID(event["proposal_id"])
        expected = [
            {"message_id": str(question_id), "role": "user", "content": "如何检查索引？"},
            {"message_id": str(answer_id), "role": "assistant", "content": "先查看执行计划。"},
        ]
        assert json.loads(model.calls[-1][-1].content) == expected
        assert db.get(AgentSession, data.session_id).summary_cursor_id == answer_id
        assert db.scalar(select(func.count()).select_from(DocumentImportTask)) == 0
        embed.assert_not_called()
        replay = conversation.prepare_turn(data.session_id, turn.turn_id, turn.message)
        assert event in [item async for item in conversation.stream_turn(graph, replay)]
        new_question, new_answer = seed_turn(db, data.session_id, "新一轮问题", "新一轮答案")

        with pytest.raises(NotFoundError):
            await DocumentImportApplicationService(import_graph, data.user_id, data.other_session_id).start_from_summary(proposal_id)
        with pytest.raises(NotFoundError):
            await DocumentImportApplicationService(import_graph, uuid4(), data.session_id).start_from_summary(proposal_id)

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_document_import_service] = lambda: imports
        path = f"/api/v1/agent/sessions/{data.session_id}/summary-proposals/{proposal_id}/draft"
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            failed = await client.post(path)
            assert failed.status_code == 200 and failed.json()["status"] == "failed"
            response = await client.post(path)
            assert response.status_code == 200 and response.json()["status"] == "awaiting_review"
            body = response.json()
            repeated = await client.post(path)
            assert repeated.json() == body
            task_id = UUID(body["task_id"])
        for call in organize.await_args_list:
            assert json.loads(call.args[0][-1].content)["会话消息"] == expected
        assert organize.await_count == 2
        snapshot = await import_graph.aget_state(imports._workflow_config(task_id))
        assert snapshot.next == ("review",) and "会话消息" not in str(snapshot.values["input"])
        await imports.edit(task_id, 1, markdown + "\n再比较索引方案。")
        assert (await imports.confirm(task_id, 2)).status == "failed"
        assert (await imports.confirm(task_id, 2)).status == "completed"
        assert (await imports.confirm(task_id, 2)).status == "completed"
        assert embed.await_count == importer.import_markdown.call_count == 2
        assert importer.import_markdown.call_args.args[0].endswith("再比较索引方案。")
        card = next(message for message in conversation.get_history(data.session_id).messages if str(message.message_id) == event["message_id"])
        assert card.summary_proposal.proposal_id == proposal_id
        assert card.draft.task_id == task_id and card.draft.status == "completed"
        assert db.scalar(select(func.count()).select_from(DocumentImportTask)) == 1

        _, second_model, _, second_events = await summarize(conversation, data.session_id, "新一轮总结。")
        assert any(event["type"] == "summary_proposal" for event in second_events)
        assert [item["message_id"] for item in json.loads(second_model.calls[-1][-1].content)] == [str(new_question), str(new_answer)]


@pytest.mark.asyncio
async def test_empty_and_failed_summaries_do_not_move_cursor(summary_environment):
    data = summary_environment
    with data.sessions() as db:
        conversation = ConversationService(db, data.user_id)
        _, _, _, empty = await summarize(conversation, data.session_id, "不会调用")
        assert "没有新的已完成对话" in empty[-1]["final_response"]
        seed_turn(db, data.session_id, "需要总结的内容", "对话答案")
        _, _, _, failed = await summarize(conversation, data.session_id, "   ")
        assert failed[-1]["type"] == "agent_error"
        assert db.get(AgentSession, data.session_id).summary_cursor_id is None
        assert db.scalar(select(func.count()).select_from(ConversationSummaryProposal)) == 0


@pytest.mark.asyncio
async def test_summary_batches_do_not_skip_unfinished_turns(summary_environment, monkeypatch):
    from app.crud import conversation_summary as queries

    data = summary_environment
    monkeypatch.setattr(queries, "MAX_SUMMARY_TURNS", 1)
    with data.sessions() as db:
        conversation = ConversationService(db, data.user_id)
        pending = conversation.prepare_turn(data.session_id, uuid4(), "稍后才有回答的问题")
        first_ids = seed_turn(db, data.session_id, "第一问", "第一答")
        second_ids = seed_turn(db, data.session_id, "第二问", "第二答")
        for ids in (first_ids, second_ids):
            _, model, _, events = await summarize(conversation, data.session_id, "本批总结。")
            assert [row["message_id"] for row in json.loads(model.calls[-1][-1].content)] == list(map(str, ids))
            assert db.get(AgentSession, data.session_id).summary_cursor_id == ids[1]
            if ids == first_ids:
                assert "还有未总结的对话" in events[-1]["final_response"]
        create_agent_message(db, session_id=data.session_id, turn_id=pending.turn_id, role="assistant", content="延迟回答")
        db.commit()
        _, model, _, events = await summarize(conversation, data.session_id, "补齐的轮次。")
        assert events[-1]["type"] == "agent_completed"
        assert [row["content"] for row in json.loads(model.calls[-1][-1].content)] == [pending.message, "延迟回答"]

"""验证同分类对照、逐项审核以及合并后的向量事务。"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.api.v1.auth import get_current_user
from app.api.v1.chat import router
from app.config.base import get_database_settings
from app.crud.knowledge_retrieval import query_similar_knowledge_chunks
from app.database import Base
from app.exceptions import ConflictError, NotFoundError
from app.main import knowagent_error_handler
from app.models.agent import AgentMessage, AgentRun, AgentSession, ConversationSummaryProposal, DocumentImportTask
from app.models.auth import User
from app.models.knowledge import Category, KnowledgeChunk, KnowledgePoint
from app.schemas.import_review import ImportItemEdit
from app.services import document_import_application_service, embedding_service, knowledge_service
from app.services.conversation_service import ConversationService
from app.services.document_import_application_service import DocumentImportApplicationService
from app.services.knowledge_import_service import KnowledgeImportService
from app.workflows.knowledge_import import graph
from app.workflows.knowledge_import.compare_points import ComparisonPlan
from app.workflows.knowledge_import.schemas.markdown import MarkdownOrganizationPlan


@pytest.fixture
def review_db(monkeypatch, tmp_path):
    engine = create_engine(get_database_settings().DATABASE_URL)
    schema = "test_import_review_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated = create_engine(engine.url.update_query_dict({"options": f"-csearch_path={schema},public"}))
    try:
        Base.metadata.create_all(isolated, tables=[
            User.__table__, AgentSession.__table__, AgentMessage.__table__, AgentRun.__table__,
            ConversationSummaryProposal.__table__, DocumentImportTask.__table__, Category.__table__,
            KnowledgePoint.__table__, KnowledgeChunk.__table__,
        ], checkfirst=False)
        sessions = sessionmaker(bind=isolated)
        settings = SimpleNamespace(UPLOAD_DIR=str(tmp_path))
        monkeypatch.setattr(graph, "SessionLocal", sessions)
        monkeypatch.setattr(document_import_application_service, "SessionLocal", sessions)
        monkeypatch.setattr(graph, "get_storage_settings", lambda: settings)
        monkeypatch.setattr(knowledge_service, "get_storage_settings", lambda: settings)
        monkeypatch.setattr(embedding_service, "get_embedding_settings", lambda: SimpleNamespace(
            QWEN_API_KEY="test-key", QWEN_BASE_URL="https://example.invalid", QWEN_EMBEDDING_MODEL="test-model",
            QWEN_EMBEDDING_TIMEOUT_SECONDS=2,
        ))
        yield sessions
    finally:
        isolated.dispose()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_review_merges_once_and_rebuilds_vectors_after_confirmation(review_db, monkeypatch, tmp_path):
    sessions = review_db
    user_id, other_id = uuid4(), uuid4()
    old_content = "失败后可以重试。"
    duplicate_content = "结果有成功和失败两个状态。"
    with sessions() as db:
        db.add_all([User(id=user_id, username="用户甲", password_hash="hash"),
                    User(id=other_id, username="用户乙", password_hash="hash")])
        db.flush()
        conversation = ConversationService(db, user_id)
        session_id = conversation.create_session("导入笔记").session_id
        importer = KnowledgeImportService(db, user_id)
        for chunk, point in importer.import_markdown(f"# Celery\n\n## 任务重试\n\n{old_content}\n\n## 结果状态\n\n{duplicate_content}\n\n## 超时设置\n\n默认超时 10 秒。"):
            chunk.embedding = [0.1] * 1024
            chunk.embedding_status = "completed"
            if point.title == "任务重试":
                target_id, old_key, old_chunk = point.id, point.object_key, chunk.id
            elif point.title == "结果状态":
                duplicate_id = point.id
        KnowledgeImportService(db, user_id).import_markdown("# 其他分类\n\n## 任务重试\n\n跨分类内容")
        KnowledgeImportService(db, other_id).import_markdown("# Celery\n\n## 任务重试\n\n他人的内容")
        category_id = db.scalar(select(Category.id).where(Category.user_id == user_id, Category.title == "Celery"))
        db.commit()
        raw = (f"## 任务重试配置\n\n{old_content}\n\n### 网络故障\n\n网络故障应指数退避。\n\n"
               f"## 结果状态\n\n{duplicate_content}\n\n## 消息优先级\n\n为消息设置优先级。\n\n"
               "## 超时设置\n\n默认超时 60 秒。\n\n## 任务重试策略\n\n重试时应记录异常代码。")
        attachment = await conversation.stage_attachment(session_id, "笔记.md", raw.encode())
        source = conversation.prepare_turn(session_id, uuid4(), "整理", attachment)

    starts = [index for index, line in enumerate(raw.splitlines(), 1) if line.startswith("## ")]
    organize = AsyncMock(return_value={"points": [{"start_line": line, "category": "existing", "category_id": str(category_id)} for line in starts]})
    compare = AsyncMock(return_value={"decisions": [
        {"source_id": 1, "action": "merge", "target_id": str(target_id), "blocks": [2], "reason": "补充网络故障策略。"},
        {"source_id": 4, "action": "review", "reason": "默认超时的结论冲突。"},
        {"source_id": 5, "action": "merge", "target_id": str(target_id), "blocks": [1], "reason": "补充异常记录方式。"},
    ]})
    model = SimpleNamespace(with_structured_output=lambda schema, method: SimpleNamespace(
        ainvoke={MarkdownOrganizationPlan: organize, ComparisonPlan: compare}[schema],
    ))
    workflow = graph.build_knowledge_import_graph(llm=model, checkpointer=InMemorySaver())
    service = DocumentImportApplicationService(workflow, user_id, session_id)
    started = await service.start(source.message_id)
    assert started["status"] == "awaiting_review", started
    task_id = started["task_id"]
    compare.assert_awaited_once()
    prompt = compare.await_args.args[0][-1].content
    assert [item["source_id"] for item in json.loads(prompt)] == [1, 4, 5]
    assert "跨分类内容" not in prompt and "他人的内容" not in prompt
    assert json.loads(prompt)[0]["candidates"][0]["content"] == old_content

    api = FastAPI()
    api.include_router(router)
    api.add_exception_handler(ConflictError, knowagent_error_handler)
    api.add_exception_handler(NotFoundError, knowagent_error_handler)
    api.state.document_import_graph = workflow
    api.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=user_id)
    path = f"/agent/sessions/{session_id}/import-tasks/{task_id}"
    async def embed_batch(batch):
        if embeddings.await_count == 1:
            raise TimeoutError("向量化服务超时")
        return [[0.2] * 1024 for _ in batch]

    embeddings = AsyncMock(side_effect=embed_batch)
    monkeypatch.setattr(embedding_service.EmbeddingsService, "embeddings_batch", embeddings)
    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as client:
        original = await client.get(f"{path}/source")
        assert original.status_code == 200 and original.content == raw.encode()
        assert original.headers["content-type"].startswith("text/plain")
        api.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=other_id)
        assert (await client.get(f"{path}/source")).status_code == 404
        api.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=user_id)
        loaded = await client.get(path)
        assert loaded.status_code == 200, loaded.text
        draft = loaded.json()["draft"]
        items = draft["review_items"]
        assert [item["action"] for item in items] == ["merge", "skip", "add", "review", "merge"]
        assert items[0]["content"] == "### 网络故障\n\n网络故障应指数退避。"
        assert items[1]["target_id"] == str(duplicate_id)
        with sessions() as db:
            assert db.get(KnowledgePoint, target_id).content == old_content
            assert db.get(KnowledgeChunk, old_chunk).embedding_status == "completed"
        blocked = await client.post(f"{path}/confirm", json={"revision": 1})
        assert blocked.status_code == 409 and "待确认" in blocked.json()["message"]
        edits = [ImportItemEdit.model_validate({key: item[key] for key in ImportItemEdit.model_fields}).model_dump(mode="json") for item in items]
        edits[3].update(action="skip")
        invalid = [dict(item) for item in edits]
        invalid[0]["target_id"] = str(uuid4())
        assert (await client.patch(path, json={"revision": 1, "items": invalid})).status_code == 409
        edited = await client.patch(path, json={"revision": 1, "items": edits})
        assert edited.status_code == 200 and edited.json()["draft"]["revision"] == 2, edited.text

        with sessions() as db:
            point = db.get(KnowledgePoint, duplicate_id)
            point.content = "审核期间已有知识点被更新。"
            db.commit()
        stale = await client.post(f"{path}/confirm", json={"revision": 2})
        assert stale.status_code == 409 and "已修改或移除" in stale.json()["message"]
        assert embeddings.await_count == 0
        edits[1].update(target_id=None)
        edited = await client.patch(path, json={"revision": 2, "items": edits})
        assert edited.status_code == 200 and edited.json()["draft"]["revision"] == 3, edited.text

        before = {path for path in tmp_path.rglob("*") if path.is_file()}
        failed = await client.post(f"{path}/confirm", json={"revision": 3})
        assert failed.status_code == 200 and failed.json()["status"] == "failed", failed.text
        assert {path for path in tmp_path.rglob("*") if path.is_file()} == before
        with sessions() as db:
            point = db.get(KnowledgePoint, target_id)
            assert point.object_key == old_key and point.content == old_content
            assert list(db.get(KnowledgeChunk, old_chunk).embedding) == pytest.approx([0.1] * 1024)
        confirmed = await client.post(f"{path}/confirm", json={"revision": 3})
        assert confirmed.status_code == 200 and confirmed.json()["status"] == "completed", confirmed.text
        assert (await client.post(f"{path}/confirm", json={"revision": 3})).json() == confirmed.json()

    with sessions() as db:
        point = db.get(KnowledgePoint, target_id)
        assert point.category_id == category_id and point.title == "任务重试"
        assert point.content == f"{old_content}\n\n### 网络故障\n\n网络故障应指数退避。\n\n重试时应记录异常代码。"
        assert point.object_key != old_key and (tmp_path / point.object_key).read_text(encoding="utf-8") == point.content
        assert point.content_titles[0]["title"] == "网络故障"
        assert db.get(KnowledgeChunk, old_chunk) is None
        points = list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.category_id == category_id)))
        assert {p.title for p in points} == {"任务重试", "结果状态", "超时设置", "消息优先级"}
        hits = query_similar_knowledge_chunks(db, [0.2] * 1024, user_id, category_id, top_k=20)
        updated_hits = [chunk for chunk, match, _, _ in hits if match.id == target_id]
        assert any("重试时应记录异常代码" in chunk.content for chunk in updated_hits)
        assert all(list(chunk.embedding) == pytest.approx([0.2] * 1024) for chunk in updated_hits)
    assert embeddings.await_count == 2
    assert embeddings.await_args_list[0].args == embeddings.await_args_list[1].args

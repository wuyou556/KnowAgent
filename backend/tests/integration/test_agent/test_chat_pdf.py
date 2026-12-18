"""验证聊天 PDF 在入口、主图和会话清理中的行为。"""

import json
from io import BytesIO
from uuid import uuid4

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pypdf import PdfWriter
from sqlalchemy import select

from app.llm.client import create_chat_model
from app.models.agent import AgentMessage
from app.services import chat_pdf, conversation_service
from app.tools.knowledge import import_tools
from tests.integration.test_agent.test_chat_images import chat_data, checkpoint_config, setup_graph, tool_call


def make_pdf(pages=1, password=None):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(612, 792)
    if password:
        writer.encrypt(password)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.fixture
def pdf_files(monkeypatch):
    calls = []
    stored = set()
    controls = {"upload_status": 200, "delete_status": 200}

    async def handler(request):
        calls.append(request.method)
        assert request.headers["authorization"] == "Bearer test-key"
        if request.method == "POST":
            data = await request.aread()
            assert data.index(b'name="purpose"') < data.index(b'name="file"')
            assert b"rich_layout_recognition" in data and b"2592000" in data
            if controls["upload_status"] != 200:
                return httpx.Response(controls["upload_status"], json={"error": "远端错误正文"})
            file_id = f"file-api-pdf-{calls.count('POST')}"
            stored.add(file_id)
            return httpx.Response(200, json={"id": file_id})
        file_id = request.url.path.split("/")[-1]
        if file_id not in stored:
            if request.method == "GET":
                return httpx.Response(400, json={"error": {"message": "file_id does not exist or is not created under your account"}})
            return httpx.Response(200, json={"id": file_id, "deleted": False})
        if request.method == "GET":
            return httpx.Response(200, json={"id": file_id, "purpose": chat_pdf.PURPOSE})
        if controls["delete_status"] != 200:
            return httpx.Response(controls["delete_status"])
        stored.remove(file_id)
        return httpx.Response(200, json={"id": file_id, "deleted": True})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setenv("DEEPSEEK_FILES_BASE_URL", "https://files.test")
    monkeypatch.setattr(chat_pdf, "get_chat_model_settings", chat_pdf.get_chat_model_settings.__wrapped__)

    def files():
        return chat_pdf.ChatPdfFiles(transport=httpx.MockTransport(handler))

    from app.services import agent_runs
    monkeypatch.setattr(agent_runs, "ChatPdfFiles", files)
    monkeypatch.setattr(conversation_service, "ChatPdfFiles", files)
    monkeypatch.setattr(import_tools, "ChatPdfFiles", files)
    return calls, stored, controls


def client(data):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=data.api), base_url="http://test")


async def upload(http, data, pdf, *, turn_id=None, retry_run_id=None):
    return await http.post("/agent/chat", data={
        "session_id": str(data.session_id), "turn_id": str(turn_id or uuid4()), "message": "说明 PDF 内容",
        **({"retry_run_id": retry_run_id} if retry_run_id else {}),
    }, files={"file": ("课件.pdf", pdf, "application/pdf")})


async def events(http, response):
    assert response.status_code == 202, response.text
    return await http.get(f"/agent/runs/{response.json()['run_id']}/events")


def file_blocks(messages):
    return [(message.type, part) for message in messages if isinstance(message.content, list)
            for part in message.content if part.get("type") == "file"]


@pytest.mark.parametrize(("contents", "reason"), [
    (make_pdf(21), "PDF 共 21 页"), (b"%PDF-broken", "PDF 损坏"),
    (make_pdf(password="secret"), "PDF 已加密"),
])
@pytest.mark.asyncio
async def test_pdf_validation_precedes_provider_and_agent(chat_data, pdf_files, contents, reason):
    model, _, _ = setup_graph(chat_data)
    async with client(chat_data) as http:
        response = await upload(http, chat_data, contents)
    assert response.status_code == 400 and reason in response.json()["message"]
    assert pdf_files[0] == [] and model.calls == []
    assert chat_data.db.scalars(select(AgentMessage)).all() == []
    assert not list(chat_data.root.rglob("*.pdf"))


@pytest.mark.asyncio
async def test_upload_routes_provider_file_in_user_message_and_keeps_id_private(chat_data, pdf_files):
    data = chat_data
    model, graph, _ = setup_graph(data, AIMessage(content="已读取"))
    async with client(data) as http:
        turn_id = uuid4()
        contents = make_pdf(20)
        response = await upload(http, data, contents, turn_id=turn_id)
        stream = await events(http, response)
        assert "已读取" in stream.text and "agent_completed" in stream.text
        history = await http.get(f"/agent/sessions/{data.session_id}/messages")
        assert history.json()["messages"][0]["attachment"]["filename"] == "课件.pdf"
        assert "file-api-" not in response.text + history.text
        replay = await upload(http, data, contents, turn_id=turn_id)
        assert replay.json()["run_id"] == response.json()["run_id"]
        assert "已读取" in (await events(http, replay)).text
    assert pdf_files[0] == ["POST"] and len(model.calls) == 1
    assert file_blocks(model.calls[0]) == [("human", {"type": "file", "file_id": "file-api-pdf-1"})]
    payload = create_chat_model()._get_request_payload(model.calls[0])
    assert payload["messages"][-1]["content"][-1] == {"type": "file", "file_id": "file-api-pdf-1"}
    assert "file-api-" not in repr((await graph.aget_state(checkpoint_config(data))).values)


@pytest.mark.asyncio
async def test_history_pdf_refreshes_expired_file_only_after_selection(chat_data, pdf_files):
    data = chat_data
    first = await data.conversation.prepare_pdf_turn(data.session_id, uuid4(), "", "课件.pdf", make_pdf())
    pdf_files[1].clear()
    model, graph, _ = setup_graph(
        data, tool_call("list_import_attachments", {"source_type": "pdf"}, "list"),
        tool_call("read_chat_pdf", {"source_message_id": str(first.message_id)}, "read"),
        AIMessage(content="已读取历史 PDF"), AIMessage(content="下一轮"),
    )
    turn = data.conversation.prepare_turn(data.session_id, uuid4(), "看看刚才那份 PDF")
    assert [event async for event in data.conversation.stream_turn(graph, turn)][-1]["type"] == "agent_completed"
    listing = next(message for message in model.calls[1] if isinstance(message, ToolMessage))
    assert json.loads(listing.text)["items"][0]["filename"] == "课件.pdf"
    assert "file-api-" not in listing.text and "object_key" not in listing.text
    assert file_blocks(model.calls[0]) == file_blocks(model.calls[1]) == []
    assert model.calls[2][0] == model.calls[1][0] == model.calls[0][0]
    assert file_blocks(model.calls[2]) == [("human", {"type": "file", "file_id": "file-api-pdf-2"})]
    assert pdf_files[0] == ["POST", "GET", "POST"]
    turn = data.conversation.prepare_turn(data.session_id, uuid4(), "普通问题")
    assert [event async for event in data.conversation.stream_turn(graph, turn)][-1]["type"] == "agent_completed"
    assert file_blocks(model.calls[-1]) == []


@pytest.mark.asyncio
async def test_pdf_provider_failure_preserves_bound_upload_for_retry(chat_data, pdf_files):
    model, _, _ = setup_graph(chat_data)
    pdf_files[2]["upload_status"] = 504
    async with client(chat_data) as http:
        response = await upload(http, chat_data, make_pdf())
        stream = await events(http, response)
    assert "AGENT_PDF_UNAVAILABLE" in stream.text
    assert model.calls == [] and len(list(chat_data.root.rglob("*.pdf"))) == 1
    assert [row.role for row in chat_data.db.scalars(select(AgentMessage))] == ["user"]


@pytest.mark.asyncio
async def test_delete_pdf_session_retries_remote_cleanup(chat_data, pdf_files):
    data = chat_data
    setup_graph(data)
    await data.conversation.prepare_pdf_turn(data.session_id, uuid4(), "", "甲.pdf", make_pdf())
    await data.conversation.prepare_pdf_turn(data.other_session, uuid4(), "", "乙.pdf", make_pdf())
    path = f"/agent/sessions/{data.session_id}"
    async with client(data) as http:
        pdf_files[2]["delete_status"] = 503
        assert (await http.delete(path)).status_code == 503
        assert len(list(data.root.rglob("*.pdf"))) == 2
        pdf_files[2]["delete_status"] = 200
        # 模拟后续清理中断，但远端原件已经被删除。
        pdf_files[1].remove("file-api-pdf-1")
        assert (await http.delete(path)).status_code == 204
    assert len(list(data.root.rglob("*.pdf"))) == 1
    assert pdf_files[1] == {"file-api-pdf-2"}


@pytest.mark.asyncio
async def test_retry_reuses_remote_id_and_removes_failed_attempt_tail(chat_data, pdf_files):
    data = chat_data
    model, graph, _ = setup_graph(data, tool_call("read_chat_pdf", {"source_message_id": str(uuid4())}, "missing"),
                                  AIMessage(content="重试成功"))
    async with client(data) as http:
        turn_id, contents = uuid4(), make_pdf()
        failed = await upload(http, data, contents, turn_id=turn_id)
        failed_events = await events(http, failed)
        assert "agent_error" in failed_events.text and "当前会话中找不到这份 PDF" in failed_events.text
        response = await upload(http, data, contents, turn_id=turn_id, retry_run_id=failed.json()["run_id"])
        assert "重试成功" in (await events(http, response)).text
    assert pdf_files[0] == ["POST", "GET"]
    assert len(model.calls) == 2
    assert not any(isinstance(msg, ToolMessage) for msg in model.calls[1])
    checkpoint = await graph.aget_state(checkpoint_config(data))
    assert sum(isinstance(msg, HumanMessage) for msg in checkpoint.values["messages"]) == 1

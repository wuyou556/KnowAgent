"""只使用模拟 HTTP 验证解析协议、切换和独立密钥。"""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app.config.document_import import DocumentImportSettings, MinerUSettings
from app.config.models import VLMSettings
from app.services.document_parsing.attachment import DocumentLimitError, validate_attachment
from app.services.document_parsing.document_parser import DocumentParser, DocumentParsingError
from app.services.document_parsing.markdown_text import remove_image_references
from app.services.document_parsing.mineru_parser import MinerUError, MinerUParser
from app.services.document_parsing.vlm_parser import VLMError, VLMParser
from app.workflows.knowledge_import.schemas.common import ImportSourceType as Source


def mineru_settings(**updates):
    return MinerUSettings(_env_file=None, **({"MINERU_POLL_INTERVAL_SECONDS": 0.001} | updates))


def import_settings(**updates):
    return DocumentImportSettings(_env_file=None, **updates)


def vlm_settings(**updates):
    return VLMSettings(_env_file=None, **({"VLM_API_KEY": "backup-test"} | updates))


def envelope(**payload):
    return httpx.Response(200, json={"code": 0, "data": payload})


@pytest.mark.asyncio
async def test_mineru_submits_uploads_polls_and_downloads_without_auth():
    calls = []

    def respond(request):
        assert "Authorization" not in request.headers
        calls.append((request.method, request.url.host, request.url.path))
        if len(calls) == 1:
            assert json.loads(request.content) == {"file_name": "document.pdf", "is_ocr": True}
            return envelope(task_id="fake-1", file_url="https://mineru.oss-cn-shanghai.aliyuncs.com/sample?signature=x")
        if len(calls) == 2:
            assert request.content == b"%PDF-1"
            return httpx.Response(200)
        if len(calls) == 3:
            return envelope(state="running")
        if len(calls) == 4:
            return envelope(state="done", markdown_url="https://cdn-mineru.openxlab.org.cn/sample.md")
        return httpx.Response(200, text="# 标题")

    mineru = MinerUParser(mineru_settings(), import_settings(), transport=httpx.MockTransport(respond))
    vlm = AsyncMock()
    assert await DocumentParser(mineru, vlm).parse(Source.PDF, "私有名.pdf", b"%PDF-1") == "# 标题"
    assert [call[0] for call in calls] == ["POST", "PUT", "GET", "GET", "GET"]
    vlm.parse.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["submit", "upload", "failed", "timeout", "download", "empty", "untrusted"])
async def test_only_mineru_failure_switches_to_backup(failure):
    def respond(request):
        if request.method == "POST":
            if failure == "submit":
                return httpx.Response(200, json={"code": -30001, "data": None})
            host = "169.254.169.254" if failure == "untrusted" else "mineru.oss-cn-shanghai.aliyuncs.com"
            return envelope(task_id="id", file_url=f"https://{host}/file")
        if request.method == "PUT":
            assert request.url.host == "mineru.oss-cn-shanghai.aliyuncs.com"
            return httpx.Response(503 if failure == "upload" else 200)
        if request.url.host == "mineru.net":
            if failure == "failed":
                return envelope(state="failed", err_code=-30012)
            if failure == "timeout":
                return envelope(state="running")
            return envelope(state="done", markdown_url="https://cdn-mineru.openxlab.org.cn/file.md")
        return httpx.Response(404 if failure == "download" else 200, text="  ")

    mineru = MinerUParser(mineru_settings(MINERU_TIMEOUT_SECONDS=0.1), import_settings(), transport=httpx.MockTransport(respond))
    vlm = AsyncMock()
    vlm.parse.return_value = "备用正文"
    assert await DocumentParser(mineru, vlm).parse(Source.IMAGE, "x.jpg", b"image") == "备用正文"
    vlm.parse.assert_awaited_once_with(Source.IMAGE, "x.jpg", b"image")


@pytest.mark.asyncio
async def test_distinguishes_user_limits_unexpected_failure_and_cancellation():
    mineru, vlm = AsyncMock(), AsyncMock()
    parser = DocumentParser(mineru, vlm)
    assert await parser.parse(Source.MARKDOWN, "a.md", b"\xef\xbb\xbf# a") == "# a"
    mineru.parse.assert_not_awaited()
    for exc in (DocumentLimitError("超过大小"), OSError(), asyncio.CancelledError()):
        mineru.parse.side_effect = exc
        with pytest.raises(type(exc)):
            await parser.parse(Source.PDF, "a.pdf", b"data")
        vlm.parse.assert_not_awaited()
    mineru.parse.side_effect = MinerUError("主路径故障")
    vlm.parse.side_effect = VLMError("备用故障")
    with pytest.raises(DocumentParsingError, match="两条文档解析链路均失败"):
        await parser.parse(Source.IMAGE, "x.png", b"data")


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["", "main-test"])
async def test_backup_does_not_use_master_key(key):
    def should_not_call(request):
        pytest.fail("不应发出备用解析请求")

    parser = VLMParser(vlm_settings(VLM_API_KEY=key), import_settings(), main_api_key="main-test", transport=httpx.MockTransport(should_not_call))
    with pytest.raises(VLMError, match="不同的备用解析密钥"):
        await parser.parse(Source.IMAGE, "a.png", b"123")


@pytest.mark.asyncio
async def test_backup_uses_separate_key_and_model_for_images_and_ocr_for_pdf():
    def respond(request):
        assert request.headers["Authorization"] == "Bearer backup-test"
        if request.url.path == "/v1/chat/completions":
            body = json.loads(request.content)
            assert body["model"] == "configured-vision"
            assert body["messages"][-1]["content"][-1]["image_url"]["url"].startswith("data:image/png;base64,")
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "图片正文"}}]})
        assert request.url.path == "/v1/tools/ocr"
        assert b"text_recognition" in request.content and b"%PDF-1" in request.content
        return httpx.Response(200, json={"page_count": 2, "pages": [
            {"index": 1, "text": "第二页", "finish_reason": "stop"},
            {"index": 0, "text": "<｜ref｜>第一页<｜/ref｜><｜box｜>定位<｜/box｜>", "finish_reason": "stop"},
        ]})

    parser = VLMParser(vlm_settings(VLM_MODEL="configured-vision"), import_settings(), main_api_key="main-test", transport=httpx.MockTransport(respond))
    assert await parser.parse(Source.IMAGE, "a.png", b"123") == "图片正文"
    assert await parser.parse(Source.PDF, "a.pdf", b"%PDF-1") == "第一页\n\n第二页"


@pytest.mark.asyncio
@pytest.mark.parametrize("reason, limit, exception", [("length", 50, VLMError), ("stop", 1, DocumentLimitError)])
async def test_pdf_rejects_truncated_pages_or_limits(reason, limit, exception):
    def respond(request):
        return httpx.Response(200, json={"page_count": 2, "pages": [
            {"index": 0, "text": "首页", "finish_reason": "stop"},
            {"index": 1, "text": "尾页", "finish_reason": reason},
        ]})
    parser = VLMParser(vlm_settings(), import_settings(DOCUMENT_IMPORT_MAX_PDF_PAGES=limit), main_api_key="main-test", transport=httpx.MockTransport(respond))
    with pytest.raises(exception):
        await parser.parse(Source.PDF, "a.pdf", b"%PDF-1")


def test_upload_validates_bytes_and_preserves_image_alt_and_code():
    with pytest.raises(ValueError, match="文件类型不符"):
        validate_attachment("a.pdf", b"not a pdf")
    assert validate_attachment("A.PDF", b"%PDF-1.7") == (Source.PDF, None)
    assert remove_image_references("![说明](img/a.png) `![代码](x)`\n\n```md\n![示例](x)\n```", strict=True) == (
        "说明 `![代码](x)`\n\n```md\n![示例](x)\n```"
    )

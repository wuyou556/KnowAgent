"""主模型的 PDF 文件上传、回读和清理。"""

import asyncio
import hashlib
import json
import logging
import re
from io import BytesIO
from uuid import UUID

import httpx
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.config.agent import get_agent_settings
from app.config.models import get_chat_model_settings
from app.crud.agent import get_agent_message, get_agent_session
from app.exceptions import PdfAttachmentError
from app.services.chat_image import session_attachment_key
from app.services.document_parsing.attachment import attachment_source_type, upload_limit
from app.services.document_parsing.http import read_limited
from app.workflows.knowledge_import.schemas.common import ImportSourceType

logger = logging.getLogger(__name__)
PURPOSE = "rich_layout_recognition"
MAX_PDF_BYTES = 32 * 1024 * 1024
# 远端文件有效期
FILE_TTL_SECONDS = 30 * 24 * 60 * 60


class PdfProviderError(RuntimeError):
    """主模型文件服务暂时不可用。"""


def chat_pdf_upload_limit() -> int:
    return min(MAX_PDF_BYTES, upload_limit())


def validate_chat_pdf(content: bytes) -> None:
    limit = chat_pdf_upload_limit()
    if len(content) > limit:
        raise PdfAttachmentError(f"PDF 文件大小超过上限 {limit} 字节")
    if not content.startswith(b"%PDF-"):
        raise PdfAttachmentError("PDF 文件头无效，请重新上传 PDF")
    limit = get_agent_settings().AGENT_MAX_PDF_PAGES
    try:
        reader = PdfReader(BytesIO(content), strict=True)
        if reader.is_encrypted:
            raise PdfAttachmentError("PDF 已加密，请解除密码保护后重新上传")
        count = len(reader.pages)
    except (PdfReadError, ValueError, RecursionError, KeyError, TypeError, IndexError, OverflowError):
        raise PdfAttachmentError("PDF 损坏或结构无效，无法读取页数") from None
    if count < 1:
        raise PdfAttachmentError("PDF 没有可读取的页面")
    if count > limit:
        raise PdfAttachmentError(f"PDF 共 {count} 页，单份最多支持 {limit} 页，请拆分后重新上传")


def valid_file_id(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"file-api-[A-Za-z0-9_-]{1,160}", value) is not None


def pdf_content_parts(text: str, attachment_id: UUID) -> list[dict]:
    return [{"type": "text", "text": text}, {"type": "pdf", "attachment_id": str(attachment_id)}]


class ChatPdfFiles:
    """仅使用主模型的密钥访问 DeepSeek 文件服务。"""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None):
        settings = get_chat_model_settings()
        self.url = settings.DEEPSEEK_FILES_BASE_URL.rstrip("/") + "/files"
        self.key = settings.DEEPSEEK_API_KEY.strip()
        self.timeout = settings.DEEPSEEK_PDF_TIMEOUT_SECONDS
        self.transport = transport

    async def upload(self, content: bytes) -> str:
        payload = await self._request(
            "POST", self.url,
            data={"purpose": PURPOSE, "expires_after[anchor]": "created_at",
                  "expires_after[seconds]": str(FILE_TTL_SECONDS)},
            files={"file": ("document.pdf", content, "application/pdf")},
        )
        file_id = payload.get("id")
        if not valid_file_id(file_id):
            raise PdfProviderError("文件服务返回了无效的文件标识")
        return file_id

    async def exists(self, file_id: str) -> bool:
        payload = await self._request("GET", self._file_url(file_id))
        if payload is None:
            return False
        if payload.get("id") != file_id or payload.get("purpose") != PURPOSE:
            raise PdfProviderError("文件服务返回的 PDF 信息不一致")
        return True

    async def delete(self, file_id: str) -> None:
        payload = await self._request("DELETE", self._file_url(file_id))
        # DeepSeek 对已经不存在的文件也返回 200，此时 deleted 为 false。
        if payload is not None and (payload.get("id") != file_id or type(payload.get("deleted")) is not bool):
            raise PdfProviderError("文件服务未确认删除结果")

    async def discard(self, file_id: str) -> None:
        """补偿清理未绑定的文件，失败时由远端有效期回收。"""
        try:
            await self.delete(file_id)
        except PdfProviderError as exc:
            logger.warning("临时 PDF 远端清理失败：%s", exc)

    def _file_url(self, file_id: str) -> str:
        if not valid_file_id(file_id):
            raise PdfProviderError("远端 PDF 文件标识无效")
        return f"{self.url}/{file_id}"

    async def _request(self, method: str, url: str, **kwargs) -> dict | None:
        if not self.key:
            raise PdfProviderError("未配置主模型密钥")
        try:
            async with asyncio.timeout(self.timeout), httpx.AsyncClient(
                timeout=self.timeout, headers={"Authorization": f"Bearer {self.key}"},
                follow_redirects=False, transport=self.transport,
            ) as client:
                async with client.stream(method, url, **kwargs) as response:
                    if method != "POST" and response.status_code == 404:
                        return None
                    if method == "GET" and response.status_code == 400 and await self._file_missing(response):
                        return None
                    if method == "POST" and response.status_code in (400, 413, 415, 422):
                        raise PdfAttachmentError("DeepSeek 无法解析此 PDF，请检查文件格式或拆分后重新上传")
                    payload = json.loads(await read_limited(response, 64 * 1024))
        except httpx.HTTPStatusError as exc:
            raise PdfProviderError(f"文件服务请求失败，状态码 {exc.response.status_code}") from None
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError) as exc:
            raise PdfProviderError(f"文件服务请求失败，异常类型 {type(exc).__name__}") from None
        if not isinstance(payload, dict):
            raise PdfProviderError("文件服务响应无效")
        return payload

    @staticmethod
    async def _file_missing(response: httpx.Response) -> bool:
        # 文件过期或已删除时，DeepSeek 的查询接口返回特定 400 错误。
        body = await anext(response.aiter_bytes(chunk_size=4096), b"")
        try:
            error = json.loads(body).get("error")
        except (ValueError, AttributeError):
            return False
        return (
            isinstance(error, dict)
            and isinstance(error.get("message"), str)
            and error["message"].startswith("file_id does not exist or is not created under your account")
        )


async def ensure_session_pdf(db, storage, files, user_id: UUID, session_id: UUID, message_id: UUID) -> tuple[str, str]:
    """按消息定位 PDF，远端过期时从经过校验的会话原件补传。"""
    session = get_agent_session(db, session_id, user_id)
    message = get_agent_message(db, session_id, message_id) if session else None
    items = message.attachments if message is not None and message.role == "user" else []
    if len(items) != 1 or attachment_source_type(items[0]) != ImportSourceType.PDF:
        raise PdfAttachmentError("当前会话中找不到这份 PDF")
    item = items[0]
    key = item.get("object_key")
    if item.get("purged") or not session_attachment_key(key, user_id, session_id):
        raise PdfAttachmentError("PDF 原件已不可用，请重新上传")
    file_id = item.get("provider_file_id")
    if valid_file_id(file_id) and await files.exists(file_id):
        return item["filename"], file_id
    try:
        content = await storage.read(key, max_bytes=chat_pdf_upload_limit() + 1)
    except (FileNotFoundError, ValueError):
        raise PdfAttachmentError("PDF 原件已不可用，请重新上传") from None
    if len(content) > chat_pdf_upload_limit():
        raise PdfAttachmentError(
            f"PDF 文件大小超过当前上传上限 {chat_pdf_upload_limit()} 字节，请重新上传或拆分文件"
        )
    if len(content) != item.get("size") or hashlib.sha256(content).hexdigest() != item.get("content_hash"):
        raise PdfAttachmentError("PDF 原件与上传记录不一致，请重新上传")
    await asyncio.to_thread(validate_chat_pdf, content)
    file_id = await files.upload(content)
    try:
        message.attachments = [item | {"provider_file_id": file_id, "provider_purpose": PURPOSE}]
        db.commit()
    except Exception:
        await files.discard(file_id)
        raise
    return item["filename"], file_id

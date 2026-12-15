"""
MinerU 轻量接口：提交、签名上传、轮询及下载。

文件大小限制	≤ 10MB
页数限制	≤ 20 页
批量支持	单文件
输出格式	仅 Markdown（CDN 链接）
调用方式	异步（提交 → 轮询）

"""

import asyncio
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.config.document_import import DocumentImportSettings, MinerUSettings
from app.services.document_parsing.attachment import DocumentLimitError
from app.services.document_parsing.http import ResponseLimitError, read_limited
from app.workflows.knowledge_import.schemas.common import ImportSourceType


class MinerUError(RuntimeError):
    """允许切换到备用解析的 MinerU 技术故障或接口限制。"""


class MinerUParser:
    def __init__(self, settings: MinerUSettings, import_settings: DocumentImportSettings, *, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.import_settings = import_settings
        self.transport = transport
        self.asset_hosts = {host.strip().lower() for host in settings.MINERU_ASSET_HOSTS.split(",") if host.strip()}

    async def parse(self, kind: ImportSourceType, filename: str, content: bytes) -> str:
        # 轻量接口限制按十进制 MB 保守处理，避免上传已知超限的文件。
        if len(content) > 10_000_000:
            raise MinerUError("MinerU 轻量接口文件大小超限")
        stage = "提交"
        base = self.settings.MINERU_BASE_URL.rstrip("/") + "/api/v1/agent/parse"
        try:
            async with asyncio.timeout(self.settings.MINERU_TIMEOUT_SECONDS), httpx.AsyncClient(
                timeout=self.settings.MINERU_TIMEOUT_SECONDS, transport=self.transport, follow_redirects=False,
            ) as client:
                payload = {"file_name": "document" + Path(filename).suffix.lower()}
                # 目前pdf一律由 ocr 处理
                if kind == ImportSourceType.PDF:
                    payload["is_ocr"] = True
                data = await self._json(client, "POST", base + "/file", json=payload)
                task_id = data.get("task_id")
                if not isinstance(task_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", task_id):
                    raise MinerUError("MinerU 返回的任务标识无效")
                stage = "上传"
                async with client.stream("PUT", self._asset_url(data.get("file_url")), content=content) as response:
                    response.raise_for_status()
                stage = "轮询"
                while True:
                    data = await self._json(client, "GET", f"{base}/{task_id}")
                    state = data.get("state")
                    if state == "done":
                        break
                    if state not in ("waiting-file", "uploading", "pending", "running"):
                        code = data.get("err_code")
                        raise MinerUError(f"MinerU 任务失败，错误码={code if type(code) is int else '未知'}")
                    await asyncio.sleep(self.settings.MINERU_POLL_INTERVAL_SECONDS)
                stage = "下载"
                async with client.stream("GET", self._asset_url(data.get("markdown_url"))) as response:
                    try:
                        body = await read_limited(response, self.import_settings.DOCUMENT_IMPORT_MAX_MARKDOWN_BYTES)
                    except ResponseLimitError:
                        raise DocumentLimitError("解析结果过大，请拆分文件后重试") from None
                markdown = body.decode("utf-8-sig")
                if not markdown.strip() or "\x00" in markdown:
                    raise MinerUError("MinerU 返回了空白或无效的 Markdown")
                return markdown
        except DocumentLimitError:
            raise
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError) as exc:
            # 第三方异常可能包含签名 URL、响应正文或请求内容，不保留异常链。
            raise MinerUError(f"MinerU {stage}失败：{type(exc).__name__}") from None

    @staticmethod
    async def _json(client: httpx.AsyncClient, method: str, url: str, **kwargs) -> dict:
        """统一处理 MinerU API 的 JSON 响应，限制响应体大小并验证业务响应结构"""
        async with client.stream(method, url, **kwargs) as response:
            payload = json.loads(await read_limited(response, 64 * 1024))
        if not isinstance(payload, dict):
            raise MinerUError("MinerU 响应结构无效")
        code = payload.get("code")
        if type(code) is not int or code != 0 or not isinstance(payload.get("data"), dict):
            raise MinerUError(f"MinerU 请求失败，错误码={code if type(code) is int else '未知'}")
        return payload["data"]

    def _asset_url(self, value: object) -> str:
        """验证 MinerU 返回的文件下载地址，防止访问不可信的外部地址"""
        if not isinstance(value, str):
            raise MinerUError("MinerU 缺少文件地址")
        url = urlsplit(value)
        if (url.scheme != "https" or url.hostname not in self.asset_hosts or url.port not in (None, 443)
                or url.username is not None or url.password is not None):
            raise MinerUError("MinerU 返回了不允许的文件地址")
        return value

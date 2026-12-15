"""按来源类型统一获得 Markdown。"""

import logging

from app.services.document_parsing.mineru_parser import MinerUError, MinerUParser
from app.services.document_parsing.vlm_parser import VLMError, VLMParser
from app.workflows.knowledge_import.schemas.common import ImportSourceType

logger = logging.getLogger(__name__)


class DocumentParsingError(RuntimeError):
    """云端主解析与备用解析均不可用。"""


class DocumentParser:
    def __init__(self, mineru: MinerUParser, vlm: VLMParser):
        self.mineru = mineru
        self.vlm = vlm

    async def parse(self, kind: ImportSourceType, filename: str, content: bytes) -> str:
        if kind == ImportSourceType.MARKDOWN:
            return content.decode("utf-8-sig")
        try:
            return await self.mineru.parse(kind, filename, content)
        except MinerUError as exc:
            logger.warning("切换备用文档解析：来源=%s，原因=%s", kind.value, exc)
        try:
            return await self.vlm.parse(kind, filename, content)
        except VLMError as exc:
            raise DocumentParsingError(f"两条文档解析链路均失败：{exc}") from None

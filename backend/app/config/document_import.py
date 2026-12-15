"""文档导入和 MinerU 配置。"""

from functools import lru_cache

from pydantic import Field

from app.config.base import ConfigBase


class DocumentImportSettings(ConfigBase):
    DOCUMENT_IMPORT_MAX_UPLOAD_BYTES: int = Field(default=10 * 1024 * 1024, gt=0)
    DOCUMENT_IMPORT_MAX_PDF_PAGES: int = Field(default=20, gt=0)
    DOCUMENT_IMPORT_MAX_MARKDOWN_BYTES: int = Field(default=1024 * 1024, gt=0)
    DOCUMENT_IMPORT_TOOL_TIMEOUT_SECONDS: float = Field(default=120, gt=0)


class MinerUSettings(ConfigBase):
    MINERU_BASE_URL: str = "https://mineru.net"
    MINERU_ASSET_HOSTS: str = "mineru.oss-cn-shanghai.aliyuncs.com,cdn-mineru.openxlab.org.cn"
    MINERU_TIMEOUT_SECONDS: float = Field(default=45, gt=0)
    MINERU_POLL_INTERVAL_SECONDS: float = Field(default=2, gt=0)


@lru_cache()
def get_document_import_settings() -> DocumentImportSettings:
    return DocumentImportSettings()


@lru_cache()
def get_mineru_settings() -> MinerUSettings:
    return MinerUSettings()

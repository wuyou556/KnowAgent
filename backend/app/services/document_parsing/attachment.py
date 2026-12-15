"""聊天附件的来源类型和原件校验。"""

from pathlib import Path

from app.config.document_import import get_document_import_settings
from app.workflows.knowledge_import.schemas.common import ImportSourceType

_EXTENSIONS = {
    ".md": ImportSourceType.MARKDOWN,
    ".markdown": ImportSourceType.MARKDOWN,
    ".pdf": ImportSourceType.PDF,
    ".png": ImportSourceType.IMAGE,
    ".jpg": ImportSourceType.IMAGE,
    ".jpeg": ImportSourceType.IMAGE,
}


class DocumentLimitError(ValueError):
    """文件超出应用规定的解析范围。"""


def source_type_for_filename(filename: str) -> ImportSourceType | None:
    return _EXTENSIONS.get(Path(filename).suffix.lower())


def attachment_source_type(attachment: dict) -> ImportSourceType | None:
    kind = source_type_for_filename(attachment.get("filename") or "")
    return kind if kind is not None and kind == attachment.get("source_type") else None


def upload_limit() -> int:
    return get_document_import_settings().DOCUMENT_IMPORT_MAX_UPLOAD_BYTES


def validate_attachment(filename: str, content: bytes) -> tuple[ImportSourceType, str | None]:
    kind = source_type_for_filename(filename)
    if kind is None:
        raise ValueError("仅支持 Markdown、PDF、PNG 和 JPEG 附件")
    if not content:
        raise ValueError("文件为空")
    if len(content) > upload_limit():
        raise ValueError(f"文件过大，上传上限为 {upload_limit()} 字节")
    if kind == ImportSourceType.MARKDOWN:
        try:
            return kind, content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("附件不是有效的 UTF-8 Markdown 文件") from None
    suffix = Path(filename).suffix.lower()
    if not content.startswith({
        ".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff",
    }[suffix]):
        raise ValueError("附件内容与文件类型不符")
    return kind, None

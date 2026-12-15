"""为主模型校验和读取当前会话的图片。"""

import base64
import hashlib
from pathlib import Path, PurePosixPath
from uuid import UUID

from app.crud.agent import get_agent_message, get_agent_session
from app.exceptions import ImageAttachmentError
from app.services.document_parsing.attachment import attachment_source_type, upload_limit

# 采用 DeepSeek 图文请求的单图上限。
MAX_IMAGE_EDGE = 8192
MAX_IMAGE_BYTES = 32 * 1024 * 1024
_JPEG_FRAME_MARKERS = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def _jpeg_dimensions(content: bytes) -> tuple[int, int]:
    # JPEG 的尺寸记录在帧头中，无需解码图片。
    offset = 2
    while offset < len(content) and content[offset] == 0xFF:
        while offset < len(content) and content[offset] == 0xFF:
            offset += 1
        if offset + 3 > len(content):
            break
        marker = content[offset]
        offset += 1
        if marker in (0xDA, 0xD9):
            break
        length = int.from_bytes(content[offset:offset + 2], "big")
        if length < 2 or offset + length > len(content):
            break
        if marker in _JPEG_FRAME_MARKERS and length >= 8:
            height = int.from_bytes(content[offset + 3:offset + 5], "big")
            width = int.from_bytes(content[offset + 5:offset + 7], "big")
            return width, height
        offset += length
    return 0, 0


def chat_image_upload_limit() -> int:
    return min(MAX_IMAGE_BYTES, upload_limit())


def validate_chat_image(filename: str, content: bytes) -> str:
    limit = chat_image_upload_limit()
    if len(content) > limit:
        raise ImageAttachmentError(f"图片文件大小超过上限 {limit} 字节")
    suffix = Path(filename).suffix.lower()
    if suffix == ".png" and content.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") and len(content) >= 33:
        width = int.from_bytes(content[16:20], "big")
        height = int.from_bytes(content[20:24], "big")
        mime = "image/png"
    elif suffix in {".jpg", ".jpeg"} and content.startswith(b"\xff\xd8\xff"):
        width, height = _jpeg_dimensions(content)
        mime = "image/jpeg"
    else:
        raise ImageAttachmentError("图片文件头无效，请上传 PNG 或 JPEG 图片")
    if not width or not height:
        raise ImageAttachmentError("无法读取图片尺寸，请重新上传 PNG 或 JPEG 图片")
    if max(width, height) > MAX_IMAGE_EDGE:
        raise ImageAttachmentError(f"图片尺寸为 {width} × {height} 像素，最长边超过 {MAX_IMAGE_EDGE} 像素")
    return mime


def session_attachment_prefix(user_id: UUID, session_id: UUID) -> str:
    return f"users/{user_id}/agent-messages/{session_id}"


def session_attachment_key(key: object, user_id: UUID, session_id: UUID) -> bool:
    if not isinstance(key, str) or "\\" in key or ":" in key:
        return False
    path = PurePosixPath(key)
    return (
        path.as_posix() == key
        and path.parent.as_posix() == session_attachment_prefix(user_id, session_id)
        and path.name not in {"", ".", ".."}
    )


def image_content_parts(text: str, attachment_id: UUID | str) -> list[dict]:
    """构造带有image附件的HumanMessage"""
    return [{"type": "text", "text": text}, {"type": "image", "attachment_id": str(attachment_id)}]


def image_data_url(mime: str, content: bytes) -> str:
    data = base64.b64encode(content).decode("ascii")
    return f"data:{mime};base64,{data}"


async def read_session_image(db, storage, user_id: UUID, session_id: UUID, message_id: UUID) -> tuple[str, str, bytes]:
    session = get_agent_session(db, session_id, user_id)
    message = get_agent_message(db, session_id, message_id) if session else None
    items = message.attachments if message is not None and message.role == "user" else []
    if len(items) != 1 or attachment_source_type(items[0]) != "image":
        raise ImageAttachmentError("当前会话中找不到这张图片")
    item = items[0]
    key = item.get("object_key")
    if item.get("purged") or not session_attachment_key(key, user_id, session_id):
        raise ImageAttachmentError("图片原件已不可用，请重新上传")
    try:
        content = await storage.read(key, max_bytes=chat_image_upload_limit() + 1)
    except (FileNotFoundError, ValueError):
        raise ImageAttachmentError("图片原件已不可用，请重新上传") from None
    mime = validate_chat_image(item["filename"], content)
    if len(content) != item.get("size") or hashlib.sha256(content).hexdigest() != item.get("content_hash"):
        raise ImageAttachmentError("图片原件与上传记录不一致，请重新上传")
    return item["filename"], mime, content

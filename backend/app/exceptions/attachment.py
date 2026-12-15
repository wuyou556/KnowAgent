"""聊天附件相关的业务异常。"""

from app.exceptions.common import KnowAgentError


class ImageAttachmentError(KnowAgentError):
    """图片不可读取或不符合主模型输入限制。"""

    code = "AGENT_IMAGE_UNAVAILABLE"


class PdfAttachmentError(KnowAgentError):
    """PDF 不可读取或不符合主模型输入限制。"""

    code = "AGENT_PDF_UNAVAILABLE"

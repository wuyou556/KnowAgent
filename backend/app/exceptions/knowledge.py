"""知识管理模块使用的业务异常。"""

from app.exceptions.common import KnowAgentError


class DuplicateError(KnowAgentError):
    """知识来源内容重复。"""

    code = "FILE_DUPLICATE"

    def __init__(self, message: str, existing_filename: str):
        super().__init__(message)
        self.existing_filename = existing_filename

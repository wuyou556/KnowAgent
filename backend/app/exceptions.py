"""全项目共用的领域异常。"""

class KnowAgentError(Exception):
    code: str = "UNKNOWN"
    retryable: bool = False

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class ValidationError(KnowAgentError):
    """文件名 / 大小 / 编码不合法。"""
    code = "VALIDATION_ERROR"


class DuplicateError(KnowAgentError):
    """content_hash 撞了。带上已有文件名，前端要显示"和哪个重了"。"""
    code = "FILE_DUPLICATE"

    def __init__(self, message: str, existing_filename: str):
        super().__init__(message)
        self.existing_filename = existing_filename

class NotFoundError(KnowAgentError):
    """source / 知识点 / 文件不存在。"""
    code = "NOT_FOUND"


class ConflictError(KnowAgentError):
    """请求与已有资源状态冲突。"""

    code = "CONFLICT"


class StorageError(KnowAgentError):
    """磁盘读写失败。可能是临时的（磁盘满、权限被占）。"""
    code = "STORAGE_ERROR"
    retryable = True


class LLMError(KnowAgentError):
    """LLM 调用本身失败：超时、限流、5xx。"""
    code = "LLM_ERROR"
    retryable = True


class LLMOutputError(KnowAgentError):
    """LLM 调通了但输出不可用：空树、JSON 格式不对、层级缺失。"""
    code = "LLM_OUTPUT_ERROR"

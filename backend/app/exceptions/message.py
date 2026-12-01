from app.exceptions.common import NotFoundError

class DraftNotFoundError(NotFoundError):
    """笔记草稿未找到"""
    code = "DRAFT_NOT_FOUND"

    # 抛出统一message进行信息脱敏
    def __init__(self):
        super().__init__("草稿不存在")
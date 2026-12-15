"""知识导入草稿解析和知识库写入服务。"""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import ConflictError
from app.models.knowledge import Category, KnowledgeChunk, KnowledgePoint
from app.schemas.knowledge_parse import CategoryDraft, KnowledgePointDraft, ParsedKnowledge
from app.services.knowledge_service import KnowledgeService
from app.services.document_parsing.markdown_text import remove_image_references
from app.utils.markdown import parse_markdown_blocks, split_markdown_lines, strip_blank_lines

PENDING_CATEGORY = "待定"
UNNAMED_POINT_TITLE = "未命名知识点"
DEFAULT_POINT_TITLES = {UNNAMED_POINT_TITLE, "未分组"}
logger = logging.getLogger(__name__)


def parse_draft_markdown(markdown: str) -> ParsedKnowledge:
    """按 H1 分类、H2 知识点、H3 及以下正文解析草稿。"""
    if "\x00" in markdown:
        raise ConflictError("草稿包含空字符")
    lines = split_markdown_lines(markdown)
    blocks, _ = parse_markdown_blocks(markdown)
    categories: list[CategoryDraft] = []
    current_category: CategoryDraft | None = None
    point_title: str | None = None
    body_start = 0
    category_keys: set[str] = set()

    def flush_point(end: int) -> None:
        nonlocal point_title
        body = strip_blank_lines(lines[body_start:end])
        if point_title is not None and current_category is not None:
            current_category.knowledge_points.append(KnowledgePointDraft(title=point_title, content=body or point_title))
        elif body:
            raise ConflictError("草稿正文必须放在二级知识点标题下")
        point_title = None

    def flush_category() -> None:
        if current_category is not None:
            if not current_category.knowledge_points:
                raise ConflictError("分类下至少需要一个知识点")
            categories.append(current_category)

    for start, end, heading in blocks:
        if heading is None or not heading.atx or heading.level > 2:
            continue
        title = heading.title.strip()
        if not title or len(title) > 200:
            raise ConflictError("分类和知识点标题须为 1 至 200 个字符")
        flush_point(start)
        if heading.level == 1:
            flush_category()
            key = title.lower()
            if key in category_keys:
                raise ConflictError(f"草稿包含重复分类：{title}")
            category_keys.add(key)
            current_category = CategoryDraft(category_id=None, title=title, knowledge_points=[])
        else:
            if current_category is None:
                raise ConflictError("知识点缺少所属分类")
            point_title = title
        body_start = end

    flush_point(len(lines))
    flush_category()
    if not categories:
        raise ConflictError("草稿至少需要一个一级标题和一个二级标题")
    return ParsedKnowledge(categories=categories)


class KnowledgeImportService:
    """把审核通过的 Markdown 草稿写入知识库。"""

    def __init__(self, db: Session, user_id: UUID):
        self.db = db
        self.user_id = user_id
        self.storage = KnowledgeService(self.db, self.user_id)
        self.created_object_keys: list[str] = []

    def import_markdown(self, markdown: str) -> list[tuple[KnowledgeChunk, KnowledgePoint]]:
        parsed = parse_draft_markdown(remove_image_references(markdown, strict=True))
        for category in parsed.categories:
            if any(point.title in DEFAULT_POINT_TITLES for point in category.knowledge_points):
                raise ConflictError(f"请为「{category.title}」分类下使用默认标题的知识点填写实际标题")
        existing_categories = {
            row.title.strip().lower(): row.id
            for row in self.db.execute(select(Category).where(Category.user_id == self.user_id)).scalars().all()
        }
        for category in parsed.categories:
            category.category_id = existing_categories.get(category.title.strip().lower())

        return self.storage._save_tree(parsed, self.created_object_keys)

    def cleanup(self) -> None:
        for object_key in self.created_object_keys:
            try:
                self.storage.storage.delete_sync(object_key)
            except OSError:
                logger.exception("清理导入文件失败")

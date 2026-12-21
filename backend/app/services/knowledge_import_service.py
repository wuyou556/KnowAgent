"""知识导入草稿解析和知识库写入服务。"""

import hashlib
import json
import logging
from collections import defaultdict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.exceptions import ConflictError
from app.models.knowledge import Category, KnowledgeChunk, KnowledgePoint
from app.schemas.import_review import ImportItemEdit, ImportReviewItem
from app.services.chunk_service import rebuild_knowledge_point_chunks
from app.schemas.knowledge_parse import CategoryDraft, KnowledgePointDraft, ParsedKnowledge
from app.services.knowledge_service import KnowledgeService
from app.services.document_parsing.markdown_text import remove_image_references
from app.utils.markdown import extract_content_titles, parse_markdown_blocks, split_markdown_lines, strip_blank_lines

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


def point_version(category_id: UUID, title: str, content: str) -> str:
    snapshot = json.dumps([str(category_id), title, content], ensure_ascii=False)
    return hashlib.sha256(snapshot.encode("utf-8")).hexdigest()


def apply_review_edits(items: list[ImportReviewItem], edits: list[ImportItemEdit]) -> list[ImportReviewItem]:
    by_id = {edit.id: edit for edit in edits}
    if len(edits) != len(items) or set(by_id) != {item.id for item in items}:
        raise ConflictError("提交的知识点与草稿不一致，请刷新后再编辑")
    if sum(len(edit.content) for edit in edits) > 2_000_000:
        raise ConflictError("草稿正文过长")
    saved = []
    for item in items:
        updated = by_id[item.id]
        data = updated.model_dump()
        category, title = updated.category.strip(), updated.title.strip()
        if any(not value or any(char in value for char in "\r\n\x00") for value in (category, title)):
            raise ConflictError("分类和知识点标题必须是单行文本")
        if updated.action == "add" and title in DEFAULT_POINT_TITLES:
            raise ConflictError("请填写实际的知识点标题")
        if "\x00" in updated.content or (updated.action in ("add", "merge") and not updated.content.strip()):
            raise ConflictError("新增知识点和合并补充内容须为有效的 Markdown 正文")
        candidate = next((c for c in item.candidates if c.id == updated.target_id and c.version), None)
        if updated.action == "merge" and candidate is None:
            raise ConflictError("请选择正文可完整审核的合并目标")
        if updated.target_id is not None and (updated.action not in ("merge", "skip") or candidate is None):
            raise ConflictError("目标知识点不属于本次审核的候选")
        if updated.action in ("merge", "skip") and updated.target_id is not None and category != item.source_category:
            raise ConflictError("合并或重复项必须保留候选所在的分类")
        data.update(category=category, title=title)
        if any(getattr(item, key) != data[key] for key in ("action", "target_id", "content")):
            data["reason"] = None
        saved.append(item.model_copy(update=data))
    return saved


class KnowledgeImportService:
    """把审核通过的 Markdown 草稿写入知识库。"""

    def __init__(self, db: Session, user_id: UUID):
        self.db = db
        self.user_id = user_id
        self.storage = KnowledgeService(self.db, self.user_id)
        self.created_object_keys: list[str] = []

    def import_markdown(self, markdown: str) -> list[tuple[KnowledgeChunk, KnowledgePoint]]:
        return self._save_new_points(parse_draft_markdown(remove_image_references(markdown, strict=True)))

    def import_review(self, items: list[ImportReviewItem]) -> list[tuple[KnowledgeChunk, KnowledgePoint]]:
        if any(item.action == "review" for item in items):
            raise ConflictError("请先处理全部待确认的知识点")

        targets = {item.target_id for item in items if item.target_id is not None}
        existing = {}
        if targets:
            try:
                existing = {point.id: point for point in self.db.scalars(select(KnowledgePoint).where(
                    KnowledgePoint.user_id == self.user_id, KnowledgePoint.id.in_(targets),
                ).order_by(KnowledgePoint.id).with_for_update(nowait=True))}
            except OperationalError as exc:
                if getattr(exc.orig, "sqlstate", None) != "55P03":
                    raise
                raise ConflictError("相关知识点正在更新，请稍后重新确认") from exc
        additions = {}
        supplements = defaultdict(list)
        for item in items:
            if item.target_id is not None:
                point = existing.get(item.target_id)
                candidate = next((c for c in item.candidates if c.id == item.target_id), None)
                if point is None or candidate is None or candidate.version != point_version(point.category_id, point.title, point.content):
                    raise ConflictError(f"「{item.title}」的对照目标已修改或移除，请重新对照后再确认")
            if item.action == "skip":
                continue
            body = remove_image_references(item.content, strict=True)
            if not body.strip():
                raise ConflictError(f"「{item.title}」的正文不能为空")
            if item.action == "merge":
                if item.target_id is None:
                    raise ConflictError("合并项缺少目标知识点")
                supplements[item.target_id].append(body)
            else:
                key = item.category.lower()
                if key not in additions:
                    additions[key] = CategoryDraft(category_id=None, title=item.category, knowledge_points=[])
                additions[key].knowledge_points.append(KnowledgePointDraft(title=item.title, content=body))

        rows = self._save_new_points(ParsedKnowledge(categories=list(additions.values()))) if additions else []
        for point_id, bodies in supplements.items():
            point = existing[point_id]
            unique = [body for body in dict.fromkeys(bodies) if body != point.content]
            if unique:
                rows.extend(self._append_to_point(point, unique))
        return rows

    def _append_to_point(self, point: KnowledgePoint, bodies: list[str]) -> list[tuple[KnowledgeChunk, KnowledgePoint]]:
        content = "\n\n".join([point.content, *bodies])
        point.object_key = self.storage._save_point_content(point.id, content, self.created_object_keys)
        point.content = content
        point.content_titles = extract_content_titles(content)
        self.db.flush()
        return [(chunk, point) for chunk in rebuild_knowledge_point_chunks(self.db, point.id)]

    def _save_new_points(self, parsed: ParsedKnowledge) -> list[tuple[KnowledgeChunk, KnowledgePoint]]:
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

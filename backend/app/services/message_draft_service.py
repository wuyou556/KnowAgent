from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.crud.agent import get_message_draft
from app.exceptions import ConflictError
from app.exceptions.message import DraftNotFoundError
from app.models.agent import AgentMessage
from app.models.knowledge import Category
from app.services.knowledge_service import KnowledgeService
from app.schemas.chat import DraftConfirmRequest, DraftResponse, DraftUpdateRequest, MessageDraft
from app.schemas.knowledge_parse import CategoryDraft, KnowledgePointDraft, ParsedKnowledge


class MessageDraftService:
    """处理绑定在助手消息上的可编辑草稿。"""

    def __init__(self, db: Session, user_id: UUID, session_id: UUID):
        self.db = db
        self.user_id = user_id
        self.session_id = session_id

    def get_draft(self, message_id: UUID) -> DraftResponse:
        message = get_message_draft(self.db, self.user_id, self.session_id, message_id)
        if message is None:
            raise DraftNotFoundError()
        return self._response(message)

    def confirm_draft(self, message_id: UUID, body: DraftConfirmRequest) -> DraftResponse:
        message = get_message_draft(
            self.db,
            self.user_id,
            self.session_id,
            message_id,
            for_update=True,
        )
        if message is None:
            raise DraftNotFoundError()
        if message.draft_status != "awaiting_review":
            raise ConflictError("当前草稿状态不允许确认")
        if message.draft_revision != body.revision:
            raise ConflictError("草稿版本已变化，请刷新后再确认")

        parsed = self._parse_markdown(message.draft_markdown or "")
        existing_categories = {
            row.title.strip().lower(): row.id
            for row in self.db.execute(
                select(Category).where(Category.user_id == self.user_id)
            ).scalars().all()
        }
        for category in parsed.categories:
            category.category_id = existing_categories.get(category.title.strip().lower())
        storage = KnowledgeService(self.db, self.user_id)
        created_object_keys: list[str] = []
        try:
            message.draft_status = "importing"
            self.db.flush()
            storage._save_tree(parsed, created_object_keys)
            message.draft_status = "completed"
            message.draft_confirmed_revision = message.draft_revision
            message.draft_error = None
            self.db.commit()
            self.db.refresh(message)
        except Exception as exc:
            self.db.rollback()
            for object_key in created_object_keys:
                try:
                    storage.storage.delete_sync(object_key)
                except OSError:
                    pass
            failed = get_message_draft(self.db, self.user_id, self.session_id, message_id, for_update=True)
            if failed is not None:
                failed.draft_status = "failed"
                failed.draft_error = "草稿入库失败，请检查分类和知识点标题后重试"
                self.db.commit()
            if isinstance(exc, ConflictError):
                raise
            raise ConflictError("草稿入库失败，请检查分类和知识点标题后重试") from exc
        return self._response(message)

    def update_draft(self, message_id: UUID, body: DraftUpdateRequest) -> DraftResponse:
        message = get_message_draft(
            self.db,
            self.user_id,
            self.session_id,
            message_id,
            for_update=True,
        )
        if message is None:
            raise DraftNotFoundError()
        if message.draft_status != "awaiting_review":
            raise ConflictError("当前草稿状态不允许编辑")
        if message.draft_revision != body.revision:
            raise ConflictError("草稿版本已变化，请刷新后再编辑")

        message.draft_markdown = body.markdown
        message.draft_revision = body.revision + 1
        message.draft_error = None
        try:
            self.db.commit()
            self.db.refresh(message)
        except Exception:
            self.db.rollback()
            raise
        return self._response(message)

    @staticmethod
    def _parse_markdown(markdown: str) -> ParsedKnowledge:
        """按 H1 分类、H2 知识点、H3 及以下正文解析草稿。"""
        import re

        lines = markdown.splitlines()
        categories: list[CategoryDraft] = []
        current_category: CategoryDraft | None = None
        current_point: KnowledgePointDraft | None = None
        content: list[str] = []

        def flush_point() -> None:
            nonlocal current_point, content
            if current_point is not None:
                current_point.content = "\n".join(content).strip() or current_point.title
                if current_category is None:
                    raise ConflictError("草稿缺少所属分类")
                current_category.knowledge_points.append(current_point)
            current_point = None
            content = []

        def flush_category() -> None:
            nonlocal current_category
            flush_point()
            if current_category is not None:
                if not current_category.knowledge_points:
                    raise ConflictError("分类下至少需要一个知识点")
                categories.append(current_category)
            current_category = None

        for line in lines:
            match = re.match(r"^\s{0,3}(#{1,6})[ \t]+(.+?)\s*#*\s*$", line)
            if match and len(match.group(1)) == 1:
                flush_category()
                current_category = CategoryDraft(category_id=None, title=match.group(2).strip(), knowledge_points=[])
            elif match and len(match.group(1)) == 2:
                flush_point()
                if current_category is None:
                    raise ConflictError("知识点缺少所属分类")
                current_point = KnowledgePointDraft(title=match.group(2).strip(), content=match.group(2).strip())
            elif current_point is not None:
                content.append(line)
        flush_category()
        if not categories:
            raise ConflictError("草稿至少需要一个一级标题和一个二级标题")
        return ParsedKnowledge(categories=categories)

    @staticmethod
    def _response(message: AgentMessage) -> DraftResponse:
        return DraftResponse(
            message_id=message.id,
            draft=MessageDraft(
                markdown=message.draft_markdown or "",
                revision=message.draft_revision or 1,
                status=message.draft_status or "awaiting_review",
                error=message.draft_error,
                confirmed_revision=message.draft_confirmed_revision,
            ),
        )




"""知识管理服务层"""
import asyncio
import hashlib
from pathlib import Path
from uuid import UUID, uuid4
from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError

from app.models.knowledge import KnowledgeSource, KnowledgePoint
from app.crud.knowledge_point import (
    create_knowledge_point,
    get_knowledge_point_by_id,
    get_knowledge_point_detail,
    get_knowledge_point_list,
    search_knowledge_points,
)
from app.crud.source import get_source_list, get_source_page
from app.config import get_settings
from app.schemas.knowledge_parse import ParsedKnowledge
from app.utils.markdown import extract_content_titles, extract_markdown_sections
from app.services.chunk_service import rebuild_knowledge_point_chunks
from app.exceptions import (
    DuplicateError,
    NotFoundError,
    StorageError,
    ValidationError,
    ConflictError,
)
from app.schemas.knowledge_point import (
    CategoryTreeItem, KnowledgePointTreeItem, KnowledgeSourceSummary,
    KnowledgeTreeResponse,
    KnowledgePointSearchItem, KnowledgePointSearchResult,
    KnowledgePointCategorySummary, KnowledgePointDetailResult,
)
from app.schemas.source import SourceListItem, SourceListResponse

# ============ 本地存储工具 ============

class LocalFileStorage:
    """本地文件存储（内置于 Service）"""

    def __init__(self, base_dir: str):
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def generate_object_key(self, filename: str, content_hash: str) -> str:
        """生成对象存储路径：YYYY/MM/DD/<完整hash>_<6位随机>.md"""
        now = datetime.now(timezone.utc)
        date_path = f"{now.year:04d}/{now.month:02d}/{now.day:02d}"
        random_suffix = uuid4().hex[:6]
        return f"{date_path}/{content_hash}_{random_suffix}.md"

    @staticmethod
    def generate_knowledge_point_object_key(knowledge_point_id: UUID, content_hash: str) -> str:
        return f"knowledge-points/{knowledge_point_id}/{content_hash}.md"

    @staticmethod
    def _write(path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    async def save(self, object_key: str, content: bytes) -> None:
        """保存文件到本地磁盘"""
        full_path = self.base_dir / object_key
        await asyncio.to_thread(self._write, full_path, content)

    def save_sync(self, object_key: str, content: bytes) -> None:
        self._write(self.base_dir / object_key, content)

    async def read(self, object_key: str) -> bytes:
        full_path = self.base_dir / object_key
        if not full_path.exists():
            # NotFoundError 而非 FileNotFoundError：文件丢了重试一万次也还是没有，
            # retryable=False 让 worker 直接判终态，不白烧三次重试。
            raise NotFoundError(f"文件不存在: {object_key}")
        return await asyncio.to_thread(full_path.read_bytes)

    async def delete(self, object_key: str) -> None:
        full_path = self.base_dir / object_key
        if full_path.exists():
            await asyncio.to_thread(full_path.unlink)

    def delete_sync(self, object_key: str) -> None:
        full_path = self.base_dir / object_key
        if full_path.exists():
            full_path.unlink()

    async def exists(self, object_key: str) -> bool:
        return await asyncio.to_thread((self.base_dir / object_key).exists)


# ============ 知识管理服务 ============

class KnowledgeService:
    """知识管理核心服务"""

    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
    ALLOWED_EXTENSIONS = {".md", ".markdown"}

    def __init__(self, db: Session):
        self.db = db
        settings = get_settings()
        self.storage = LocalFileStorage(settings.UPLOAD_DIR)

    # ---------- 内部工具 ----------
    def _save_tree(self, source_id: UUID, parsed: ParsedKnowledge, created_object_keys: list[str]) -> None:
        """持久化分类与知识点，并记录需要在事务失败时清理的文件。"""
        for category in parsed.categories:
            if category.category_id is not None:
                category_row = self.db.get(KnowledgePoint, category.category_id)
                if category_row is None or category_row.node_type != "category":
                    raise ConflictError("目标分类不存在或已失效")
            else:
                existing = self.db.execute(
                select(KnowledgePoint.id).where(
                    KnowledgePoint.node_type == "category",
                    func.lower(func.trim(KnowledgePoint.title))
                    == func.lower(func.trim(category.title)),
                )
            ).first()
                if existing:
                    raise ConflictError("分类名称已存在，请选择已有分类")
                category_row = create_knowledge_point(
                    db=self.db, source_id=source_id, category_id=None,
                    node_type="category", title=category.title, full_title=category.title,
                )
            for point in category.knowledge_points:
                point_id = uuid4()
                content = point.content.strip()
                content_bytes = content.encode("utf-8")
                content_hash = hashlib.sha256(content_bytes).hexdigest()
                object_key = self.storage.generate_knowledge_point_object_key(
                    point_id,
                    content_hash,
                )
                created_object_keys.append(object_key)
                try:
                    self.storage.save_sync(object_key, content_bytes)
                except OSError as exc:
                    raise StorageError("知识点 Markdown 文件存储失败") from exc

                create_knowledge_point(
                    db=self.db,
                    id=point_id,
                    source_id=source_id,
                    category_id=category_row.id,
                    node_type="knowledge_point",
                    title=point.title,
                    full_title=f"{category_row.title}/{point.title}",
                    content=content,
                    content_titles=extract_content_titles(content),
                    object_key=object_key,
                )
                rebuild_knowledge_point_chunks(self.db, point_id)
        
    # ---------- 对外接口 ----------

    async def upload_markdown(self, filename: str, file_content: bytes) -> KnowledgeSource:
        """
        上传 Markdown 文件

        流程：
        1. 校验文件名、大小、编码
        2. 计算哈希
        3. 上传到存储
        4. 写数据库（靠 content_hash 唯一约束兜底并发）
        5. 插入冲突时删除已上传文件，抛出 DuplicateError
        """
        # 1. 校验
        self._validate_filename(filename)
        self._validate_size(file_content)
        self._validate_encoding(file_content)

        # 2. 计算哈希
        content_hash = self._calculate_hash(file_content)

        # 3. 生成路径并保存文件
        object_key = self.storage.generate_object_key(filename, content_hash)
        try:
            await self.storage.save(object_key, file_content)
        except Exception as e:
            # 不把 str(e) 放进 message —— 它会进 HTTP 响应，可能带磁盘路径。
            # 原始异常靠 from e 挂在 __cause__ 上，logger.exception 能打出全栈。
            raise StorageError("文件存储失败") from e

        # 4. 写数据库（所有 DB 操作串在一次 to_thread 里）
        now = datetime.now(timezone.utc)
        source = KnowledgeSource(
            id=uuid4(),
            name=filename,
            source_type="markdown",
            content_hash=content_hash,
            object_key=object_key,
            file_size=len(file_content),
            parse_status="pending",
            retry_count=0,
            created_at=now,
            updated_at=now,
        )
        try:
            source = await asyncio.to_thread(self._persist_source, source)
        except IntegrityError:
            # 并发冲突：内容已存在
            await self.storage.delete(object_key)
            existing = await asyncio.to_thread(self._find_by_hash, content_hash)
            if existing:
                raise DuplicateError(
                    f"文件内容已存在（已有文件: {existing.name}）",
                    existing_filename=existing.name,
                )
            # 罕见竞态：唯一约束报冲突，但按 hash 又查不到记录。
            # retryable=True，语义上"请重试"是对的。
            raise StorageError("数据库写入冲突，请重试")

        return source

    def confirm_source(self, source_id, parsed_input) -> KnowledgeSource:
        source = self.db.execute(select(KnowledgeSource).where(KnowledgeSource.id == source_id).with_for_update()).scalar_one_or_none()
        if not source:
            raise NotFoundError(f"source 不存在：{source_id}")
        if source.parse_status != "awaiting_confirm":
            raise ValidationError(f"当前状态 {source.parse_status}，无法确认")
        parsed = parsed_input if isinstance(parsed_input, ParsedKnowledge) else ParsedKnowledge.model_validate(parsed_input)
        created_object_keys: list[str] = []
        try:
            self._save_tree(source_id, parsed, created_object_keys)
            source.parse_status = "confirmed"
            source.parsed_result = None
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            for object_key in created_object_keys:
                try:
                    self.storage.delete_sync(object_key)
                except OSError:
                    pass
            if isinstance(exc, IntegrityError) and getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == "uq_knowledge_category_normalized_title":
                raise ConflictError("分类名称已存在，请选择已有分类") from exc
            raise
        return source

    def reject_source(self, source_id) -> KnowledgeSource:
        source = self.db.get(KnowledgeSource, source_id)
        if not source:
            raise NotFoundError(f"source 不存在：{source_id}")
        if source.parse_status != "awaiting_confirm":
            raise ValidationError(f"当前状态 {source.parse_status}，无法拒绝")
        source.parse_status = "rejected"
        source.parsed_result = None
        self.db.commit()
        return source


    def search_knowledge_points(self, keyword: str) -> KnowledgePointSearchResult:
        rows = search_knowledge_points(self.db, keyword, limit=20)
        return KnowledgePointSearchResult(items=[
            KnowledgePointSearchItem(id=row.id, name=row.title, full_title=row.full_title)
            for row in rows
        ])

    def _get_tool_sections(self, kp_id):
        """读取知识点并校验目录与正文，避免章节键指向错误内容。"""
        point = get_knowledge_point_by_id(self.db, kp_id)
        if point is None or point.node_type != "knowledge_point":
            raise NotFoundError(f"知识点不存在：{kp_id}")
        try:
            sections = extract_markdown_sections(point.content or "")
        except ValueError:
            raise ValidationError("知识点 Markdown 目录无法解析") from None
        titles = point.content_titles or []
        actual = [{k: section[k] for k in ("chapter_key", "title", "level", "path", "order")}
                  for section in sections if section["chapter_key"] != "preamble"]
        if titles != actual:
            raise ValidationError("知识点目录与 Markdown 内容不一致，请先更新知识点")
        # Section splitting and title extraction must agree on each heading, not
        # just their count; malformed/ambiguous fences must never misroute text.
        for section in sections:
            if section["chapter_key"] == "preamble":
                continue
            section_titles = extract_content_titles(section["markdown"])
            if not section_titles or any(
                section_titles[0][field] != section[field] for field in ("title", "level")
            ):
                raise ValidationError("知识点 Markdown 目录无法解析")
        return point, sections

    def get_knowledge_outline(self, kp_id) -> dict:
        point, sections = self._get_tool_sections(kp_id)
        chapters = []
        for section in sections:
            if section["chapter_key"] == "preamble":
                chapters.append({"chapter_key": "preamble", "title": "前言", "level": 0, "path": [], "order": 0})
            else:
                chapters.append({k: section[k] for k in ("chapter_key", "title", "level", "path", "order")})
        return {"id": point.id, "name": point.title, "full_title": point.full_title,
                "object_key": point.object_key, "chapters": chapters}

    def get_knowledge_content(self, kp_id, chapter_keys: list[str]) -> dict:
        point, sections = self._get_tool_sections(kp_id)
        by_key = {section["chapter_key"]: section for section in sections}
        missing = [key for key in chapter_keys if key not in by_key]
        if missing:
            raise ValidationError(f"章节不存在：{', '.join(missing)}")
        return {"id": point.id, "name": point.title, "full_title": point.full_title,
                "object_key": point.object_key,
                "chapters": [{"chapter_key": key, "title": by_key[key]["title"] or "前言",
                              "path": by_key[key]["path"], "content": by_key[key]["markdown"]}
                             for key in chapter_keys]}

    def get_category_tree(self) -> KnowledgeTreeResponse:
        points = get_knowledge_point_list(self.db)
        sources = {source.id: source for source in get_source_list(self.db)}
        categories = [point for point in points if point.node_type == "category"]
        knowledge_points_by_category: dict[UUID, list] = {}
        for point in points:
            if point.node_type == "knowledge_point" and point.category_id is not None:
                knowledge_points_by_category.setdefault(point.category_id, []).append(point)

        result: list[CategoryTreeItem] = []
        for category in categories:
            source = sources.get(category.source_id)
            result.append(
                CategoryTreeItem(
                    id=category.id,
                    title=category.title,
                    node_type=category.node_type,
                    full_title=category.full_title,
                    source=(
                        KnowledgeSourceSummary(id=source.id, name=source.name)
                        if source is not None
                        else None
                    ),
                    knowledge_points=[
                        KnowledgePointTreeItem(
                            id=point.id,
                            title=point.title,
                            node_type=point.node_type,
                            full_title=point.full_title,
                            object_key=point.object_key or "",
                        )
                        for point in knowledge_points_by_category.get(category.id, [])
                    ],
                )
            )
        return KnowledgeTreeResponse(categories=result)

    def get_knowledge_point_detail(self, kp_id) -> KnowledgePointDetailResult:
        row = get_knowledge_point_detail(self.db, kp_id)
        if row is None:
            raise NotFoundError(f"知识点不存在：{kp_id}")
        point, category, source = row
        if point.node_type != "knowledge_point" or category is None:
            raise ValidationError("只有 KnowledgePoint 支持详情查询")
        return KnowledgePointDetailResult(
            id=point.id,
            title=point.title,
            node_type=point.node_type,
            full_title=point.full_title,
            category=KnowledgePointCategorySummary(id=category.id, title=category.title),
            source=(
                KnowledgeSourceSummary(id=source.id, name=source.name)
                if source is not None
                else None
            ),
            content=point.content or "",
            content_titles=point.content_titles or [],
            object_key=point.object_key or "",
            created_at=point.created_at,
            updated_at=point.updated_at,
        )

    def list_sources(self, page: int, page_size: int) -> SourceListResponse:
        """上传记录分页，覆盖全部 parse_status。"""
        rows, total = get_source_page(self.db, page, page_size)
        return SourceListResponse(
            items=[
                SourceListItem(
                    source_id=row.id,
                    filename=row.name,
                    status=row.parse_status,
                    created_at=row.created_at,
                )
                for row in rows
            ],
            total=total,
            page=page,
            page_size=page_size,
        )


    # ---------- 同步 DB 操作（在线程池里执行） ----------

    def _persist_source(self, source: KnowledgeSource) -> KnowledgeSource:
        """插入并刷新，整个 DB 操作在一次线程调用内完成"""
        try:
            self.db.add(source)
            self.db.commit()
            self.db.refresh(source)
            return source
        except IntegrityError:
            self.db.rollback()
            raise

    def _find_by_hash(self, content_hash: str) -> KnowledgeSource | None:
        return (
            self.db.query(KnowledgeSource)
            .filter(KnowledgeSource.content_hash == content_hash)
            .first()
        )

    # ---------- 校验工具 ----------

    def _validate_filename(self, filename: str) -> None:
        if not filename:
            raise ValidationError("文件名为空")
        file_ext = Path(filename).suffix.lower()
        if not file_ext or file_ext not in self.ALLOWED_EXTENSIONS:
            raise ValidationError(
                f"不支持的文件类型。仅支持 {', '.join(self.ALLOWED_EXTENSIONS)}"
            )

    def _validate_size(self, content: bytes) -> None:
        size = len(content)
        if size == 0:
            raise ValidationError("文件为空")
        if size > self.MAX_FILE_SIZE:
            raise ValidationError(
                f"文件过大，最大支持 {self.MAX_FILE_SIZE // 1024 // 1024}MB"
            )

    def _validate_encoding(self, content: bytes) -> str:
        try:
            return content.decode("utf-8")
        except UnicodeDecodeError:
            raise ValidationError("文件编码错误，请使用 UTF-8 编码")

    def _calculate_hash(self, content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()

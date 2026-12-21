"""知识管理服务层"""
import asyncio
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TextIO
from uuid import UUID, uuid4
from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError

from app.models.knowledge import Category, KnowledgeChunk, KnowledgePoint
from app.crud.knowledge_point import (
    create_knowledge_point,
    get_knowledge_point_by_id,
    get_knowledge_point_detail,
    get_knowledge_point_list,
    search_knowledge_points,
)
from app.config.base import get_storage_settings
from app.schemas.knowledge_parse import ParsedKnowledge
from app.utils.markdown import extract_content_titles, extract_markdown_sections
from app.services.chunk_service import rebuild_knowledge_point_chunks
from app.exceptions import (
    NotFoundError,
    ConflictError,
)
from app.schemas.knowledge_point import (
    CategoryTreeItem, KnowledgePointTreeItem,
    KnowledgeTreeResponse,
    KnowledgePointSearchItem, KnowledgePointSearchResult,
    KnowledgePointCategorySummary, KnowledgePointDetailResult,
)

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

    def _path(self, object_key: str) -> Path:
        path = (self.base_dir / object_key).resolve()
        if not path.is_relative_to(self.base_dir):
            raise ValueError("文件路径无效")
        return path

    @staticmethod
    def _write(path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    async def save(self, object_key: str, content: bytes) -> None:
        """保存文件到本地磁盘"""
        full_path = self._path(object_key)
        await asyncio.to_thread(self._write, full_path, content)

    def _unredirected_path(self, object_key: str) -> Path:
        path = self.base_dir / object_key
        if self._path(object_key) != path or path == self.base_dir:
            raise ValueError("文件路径无效")
        return path

    async def save_atomic(self, object_key: str, content: bytes) -> None:
        """先写完临时文件再替换，避免读取到只保存了一部分的原文。"""
        path = self._unredirected_path(object_key)

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = None
            try:
                with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as file:
                    temp = Path(file.name)
                    file.write(content)
                temp.replace(path)
            finally:
                if temp is not None:
                    temp.unlink(missing_ok=True)

        task = asyncio.create_task(asyncio.to_thread(write))
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            # 等磁盘写入结束后再退出会话锁，避免会话删除后又创建文件。
            await asyncio.gather(task, return_exceptions=True)
            raise

    def open_text(self, object_key: str) -> TextIO:
        return self._unredirected_path(object_key).open(encoding="utf-8", newline="")

    def save_sync(self, object_key: str, content: bytes) -> None:
        self._write(self._path(object_key), content)

    async def read(self, object_key: str, *, max_bytes: int | None = None) -> bytes:
        full_path = self._path(object_key)
        if max_bytes is None:
            return await asyncio.to_thread(full_path.read_bytes)
        if full_path != self.base_dir / object_key:
            raise ValueError("图片路径无效")

        def read_bounded() -> bytes:
            with full_path.open("rb") as file:
                return file.read(max_bytes)

        return await asyncio.to_thread(read_bounded)

    async def delete(self, object_key: str) -> None:
        full_path = self._path(object_key)
        if full_path.exists():
            await asyncio.to_thread(full_path.unlink)

    def delete_sync(self, object_key: str) -> None:
        full_path = self._path(object_key)
        if full_path.exists():
            full_path.unlink()

    async def delete_directory_files(self, object_key: str) -> None:
        """删除受控平面目录中的文件，并拒绝路径重定向。"""
        path = self.base_dir / object_key
        if self._path(object_key) != path or path == self.base_dir:
            raise ValueError("附件目录路径无效")

        def delete_files() -> None:
            try:
                entries = list(path.iterdir())
            except FileNotFoundError:
                return
            if any(entry.is_dir() for entry in entries):
                raise OSError("附件目录包含意外的子目录")
            for entry in entries:
                entry.unlink(missing_ok=True)
            try:
                path.rmdir()
            except FileNotFoundError:
                pass

        await asyncio.to_thread(delete_files)

    async def exists(self, object_key: str) -> bool:
        return await asyncio.to_thread((self._path(object_key)).exists)


# ============ 知识管理服务 ============

class KnowledgeService:
    """知识管理核心服务"""

    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
    ALLOWED_EXTENSIONS = {".md", ".markdown"}

    def __init__(self, db: Session, user_id: UUID):
        self.db = db
        self.user_id = user_id
        settings = get_storage_settings()
        self.storage = LocalFileStorage(settings.UPLOAD_DIR)

    # ---------- 内部工具 ----------
    def _save_tree(
        self, parsed: ParsedKnowledge, created_object_keys: list[str],
    ) -> list[tuple[KnowledgeChunk, KnowledgePoint]]:
        """写入分类和知识点，并返回本次生成的分块及其所属知识点。"""
        rows = []
        for category in parsed.categories:
            if category.category_id is not None:
                category_row = self.db.execute(select(Category).where(Category.id == category.category_id, Category.user_id == self.user_id)).scalar_one_or_none()
                if category_row is None:
                    raise ConflictError("目标分类不存在或已失效")
            else:
                existing = self.db.execute(
                select(Category.id).where(
                    Category.user_id == self.user_id,
                    func.lower(func.trim(Category.title))
                    == func.lower(func.trim(category.title)),
                )
            ).first()
                if existing:
                    raise ConflictError("分类名称已存在，请选择已有分类")
                category_row = Category(title=category.title, user_id=self.user_id)
                self.db.add(category_row)
                self.db.flush()
            for point in category.knowledge_points:
                point_id = uuid4()
                content = point.content
                object_key = self._save_point_content(point_id, content, created_object_keys)

                knowledge_point = create_knowledge_point(
                    db=self.db,
                    user_id=self.user_id,
                    id=point_id,
                    category_id=category_row.id,
                    title=point.title,
                    full_title=f"{category_row.title}/{point.title}",
                    content=content,
                    content_titles=extract_content_titles(content),
                    object_key=object_key,
                )
                chunks = rebuild_knowledge_point_chunks(self.db, point_id)
                rows.extend((chunk, knowledge_point) for chunk in chunks)
        return rows

    def _save_point_content(self, point_id: UUID, content: str, created_object_keys: list[str]) -> str:
        raw = content.encode("utf-8")
        key = self.storage.generate_knowledge_point_object_key(point_id, hashlib.sha256(raw).hexdigest())
        object_key = f"users/{self.user_id}/{key}"
        created_object_keys.append(object_key)
        self.storage.save_sync(object_key, raw)
        return object_key

    # ---------- 对外接口 ----------

    def search_knowledge_points(self, keyword: str) -> KnowledgePointSearchResult:
        rows = search_knowledge_points(self.db, keyword, limit=20, user_id=self.user_id)
        return KnowledgePointSearchResult(items=[
            KnowledgePointSearchItem(id=row.id, name=row.title, full_title=row.full_title)
            for row in rows
        ])

    def _get_tool_sections(self, kp_id):
        """读取知识点并校验目录与正文，避免章节键指向错误内容。"""
        point = get_knowledge_point_by_id(self.db, kp_id, self.user_id)
        if point is None:
            raise NotFoundError(f"知识点不存在：{kp_id}")
        sections = extract_markdown_sections(point.content or "")
        titles = point.content_titles or []
        actual_titles = extract_content_titles(point.content or "")
        if titles != actual_titles:
            raise ValueError("知识点目录与 Markdown 内容不一致，请先更新知识点")
        # 分段只按一级、二级标题切片，因此目录一致性应校验正文中的全部标题。
        # 同时校验每个切片的首标题，避免章节键错误地指向其他正文。
        for section in sections:
            if section["chapter_key"] == "preamble":
                continue
            section_titles = extract_content_titles(section["markdown"])
            if not section_titles or any(
                section_titles[0][field] != section[field] for field in ("title", "level")
            ):
                raise ValueError("知识点 Markdown 目录无法解析")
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
            raise ValueError(f"章节不存在：{', '.join(missing)}")
        return {"id": point.id, "name": point.title, "full_title": point.full_title,
                "object_key": point.object_key,
                "chapters": [{"chapter_key": key, "title": by_key[key]["title"] or "前言",
                              "path": by_key[key]["path"], "content": by_key[key]["markdown"]}
                             for key in chapter_keys]}

    def get_category_tree(self) -> KnowledgeTreeResponse:
        points = get_knowledge_point_list(self.db, self.user_id)
        categories = self.db.execute(select(Category).where(Category.user_id == self.user_id).order_by(Category.created_at, Category.id)).scalars().all()
        knowledge_points_by_category: dict[UUID, list] = {}
        for point in points:
            knowledge_points_by_category.setdefault(point.category_id, []).append(point)

        result = [
            CategoryTreeItem(
                id=category.id,
                title=category.title,
                knowledge_points=[
                    KnowledgePointTreeItem(id=point.id, title=point.title,
                                           full_title=point.full_title, object_key=point.object_key)
                    for point in knowledge_points_by_category.get(category.id, [])
                ],
            )
            for category in categories
        ]
        return KnowledgeTreeResponse(categories=result)

    def get_knowledge_point_detail(self, kp_id) -> KnowledgePointDetailResult:
        row = get_knowledge_point_detail(self.db, kp_id, self.user_id)
        if row is None:
            raise NotFoundError(f"知识点不存在：{kp_id}")
        point, category = row
        if category is None:
            raise ValueError("只有 KnowledgePoint 支持详情查询")
        return KnowledgePointDetailResult(
            id=point.id,
            title=point.title,
            full_title=point.full_title,
            category=KnowledgePointCategorySummary(id=category.id, title=category.title),
            content=point.content or "",
            content_titles=point.content_titles or [],
            object_key=point.object_key or "",
            created_at=point.created_at,
            updated_at=point.updated_at,
        )

    # ---------- 校验工具 ----------

    def _validate_filename(self, filename: str) -> None:
        if not filename:
            raise ValueError("文件名为空")
        file_ext = Path(filename).suffix.lower()
        if not file_ext or file_ext not in self.ALLOWED_EXTENSIONS:
            raise ValueError(
                f"不支持的文件类型。仅支持 {', '.join(self.ALLOWED_EXTENSIONS)}"
            )

    def _validate_size(self, content: bytes) -> None:
        size = len(content)
        if size == 0:
            raise ValueError("文件为空")
        if size > self.MAX_FILE_SIZE:
            raise ValueError(
                f"文件过大，最大支持 {self.MAX_FILE_SIZE // 1024 // 1024}MB"
            )

    def _validate_encoding(self, content: bytes) -> str:
        return content.decode("utf-8")

    def _calculate_hash(self, content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()

"""知识管理服务层"""
import asyncio
import hashlib
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.models.knowledge import KnowledgeSource
from app.crud.knowledge_point import (
    create_knowledge_point,
    get_knowledge_point_content,
    get_knowledge_point_list,
    get_knowledge_point_relations,
    search_knowledge_points,
)
from app.crud.source import get_source_list, get_source_page
from app.crud.task import create_embed_task
from app.config import get_settings
from app.schemas.knowledge_parse import ParsedKnowledge, build_full_titles
from app.exceptions import (
    DuplicateError,
    NotFoundError,
    StorageError,
    ValidationError,
)
from app.schemas.knowledge_point import (
    SourceTreeResponse, KnowledgePointNode, SourceTree,
    KnowledgePointContentResult, KnowledgePointSearchItem, KnowledgePointSearchResult,
    KnowledgePointSummary, RelatedKnowledgeResult,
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
    def _write(path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    async def save(self, object_key: str, content: bytes) -> None:
        """保存文件到本地磁盘"""
        full_path = self.base_dir / object_key
        await asyncio.to_thread(self._write, full_path, content)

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
    def _save_tree(self, source_id, parsed: ParsedKnowledge) -> None:
        """入口:遍历顶层大知识点,逐棵调用 _save_node。"""
        for major in parsed.major_points:
            self._save_node(source_id, major, parent_id=None)

    def _save_node(self, source_id, node, parent_id) -> None:
        """知识点入库，DFS 递归写三层树。仅最小知识点（level=3）建向量化 task。"""
        kp = create_knowledge_point(
            db=self.db,
            source_id=source_id,
            title=node.title,
            full_title=node.full_title,
            level=node.level,
            parent_id=parent_id,
            content=getattr(node, "content", None),
        )
        if node.level == 3:
            create_embed_task(db=self.db, knowledge_point_id=kp.id)
        for child in getattr(node, "children", []):
            self._save_node(source_id, child, kp.id)
        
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
        source = self.db.get(KnowledgeSource, source_id)
        if not source:
            raise NotFoundError(f"source 不存在：{source_id}")
        if source.parse_status != "awaiting_confirm":
            raise ValidationError(f"当前状态 {source.parse_status}，无法确认")
        parsed = build_full_titles(parsed_input)
        self._save_tree(source_id, parsed)
        source.parse_status = "confirmed"
        source.parsed_result = None
        self.db.commit()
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

    def get_knowledge_content(self, kp_id) -> KnowledgePointContentResult:
        row = get_knowledge_point_content(self.db, kp_id)
        if row is None:
            raise NotFoundError(f"知识点不存在：{kp_id}")
        return KnowledgePointContentResult(
            id=row.id,
            name=row.title,
            full_title=row.full_title,
            level=row.level,
            content=row.content,
        )

    def get_related_knowledge(self, kp_id) -> RelatedKnowledgeResult:
        rows = get_knowledge_point_relations(self.db, kp_id)
        if rows is None:
            raise NotFoundError(f"知识点不存在：{kp_id}")

        target, parent, children, siblings = rows

        def to_summary(row) -> KnowledgePointSummary:
            return KnowledgePointSummary(
                id=row.id,
                name=row.title,
                full_title=row.full_title,
                level=row.level,
            )

        return RelatedKnowledgeResult(
            knowledge_point=to_summary(target),
            parent=to_summary(parent) if parent is not None else None,
            children=[to_summary(row) for row in children],
            siblings=[to_summary(row) for row in siblings],
        )

    def get_source_tree(self) -> SourceTreeResponse:
        points = get_knowledge_point_list(self.db)
        sources = {source.id: source.name for source in get_source_list(self.db)}

        by_parent = {}
        roots = []
        for point in points:
            if point.parent_id is None:
                roots.append(point)
            else:
                by_parent.setdefault(point.parent_id, []).append(point)

        def build(parent_id):
            return [
                KnowledgePointNode(
                    id=point.id,
                    title=point.title,
                    full_title=point.full_title,
                    level=point.level,
                    children=build(point.id),
                )
                for point in by_parent.get(parent_id, [])
            ]

        trees = {}
        for root in roots:
            node = KnowledgePointNode(
                id=root.id, title=root.title, full_title=root.full_title,
                level=root.level, children=build(root.id)
            )
            trees.setdefault(root.source_id, []).append(node)

        return SourceTreeResponse(sources=[
            SourceTree(source_id=sid, source_name=sources.get(sid, ""), points=nodes)
            for sid, nodes in trees.items()
        ])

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

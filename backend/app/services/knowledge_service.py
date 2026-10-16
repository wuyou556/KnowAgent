"""知识管理服务层"""
import asyncio
import hashlib
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.models.knowledge import KnowledgeSource
from app.config import get_settings


# ============ 自定义异常 ============

class KnowledgeServiceError(Exception):
    """业务异常基类"""
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class FileValidationError(KnowledgeServiceError):
    """文件校验错误"""
    pass


class FileDuplicateError(KnowledgeServiceError):
    """文件重复"""
    def __init__(self, message: str, existing_filename: str):
        super().__init__(message, status_code=409)
        self.existing_filename = existing_filename


class FileStorageError(KnowledgeServiceError):
    """存储错误"""
    def __init__(self, message: str):
        super().__init__(message, status_code=500)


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
            raise FileNotFoundError(f"文件不存在: {object_key}")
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

    # ---------- 对外接口 ----------

    async def upload_markdown(self, filename: str, file_content: bytes) -> KnowledgeSource:
        """
        上传 Markdown 文件

        流程：
        1. 校验文件名、大小、编码
        2. 计算哈希
        3. 上传到存储
        4. 写数据库（靠 content_hash 唯一约束兜底并发）
        5. 插入冲突时删除已上传文件，抛出 FileDuplicateError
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
            raise FileStorageError(f"文件存储失败: {str(e)}")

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
                raise FileDuplicateError(
                    f"文件内容已存在（已有文件: {existing.name}）",
                    existing_filename=existing.name,
                )
            raise FileStorageError("数据库写入冲突，请重试")

        return source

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
            raise FileValidationError("文件名为空")
        file_ext = Path(filename).suffix.lower()
        if not file_ext or file_ext not in self.ALLOWED_EXTENSIONS:
            raise FileValidationError(
                f"不支持的文件类型。仅支持 {', '.join(self.ALLOWED_EXTENSIONS)}"
            )

    def _validate_size(self, content: bytes) -> None:
        size = len(content)
        if size == 0:
            raise FileValidationError("文件为空")
        if size > self.MAX_FILE_SIZE:
            raise FileValidationError(
                f"文件过大，最大支持 {self.MAX_FILE_SIZE // 1024 // 1024}MB"
            )

    def _validate_encoding(self, content: bytes) -> str:
        try:
            return content.decode("utf-8")
        except UnicodeDecodeError:
            raise FileValidationError("文件编码错误，请使用 UTF-8 编码")

    def _calculate_hash(self, content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()
"""知识管理服务层"""
import asyncio
import hashlib
from pathlib import Path
from typing import BinaryIO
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
        """初始化存储目录"""
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _generate_object_key(self, filename: str, content_hash: str) -> str:
        """
        生成对象存储路径
        格式: YYYY/MM/DD/<完整hash>_<6位随机>.md

        完整 hash 确保内容唯一，随机后缀防止极端冲突
        """
        now = datetime.now(timezone.utc)
        date_path = f"{now.year:04d}/{now.month:02d}/{now.day:02d}"
        random_suffix = uuid4().hex[:6]
        object_key = f"{date_path}/{content_hash}_{random_suffix}.md"
        return object_key

    async def save(self, object_key: str, content: bytes) -> None:
        """保存文件到本地磁盘"""
        full_path = self.base_dir / object_key
        full_path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(full_path.write_bytes, content)

    async def delete(self, object_key: str) -> None:
        """删除文件"""
        full_path = self.base_dir / object_key
        if full_path.exists():
            await asyncio.to_thread(full_path.unlink)

    async def exists(self, object_key: str) -> bool:
        """检查文件是否存在"""
        return (self.base_dir / object_key).exists()


# ============ 知识管理服务 ============

class KnowledgeService:
    """知识管理核心服务"""

    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
    CHUNK_SIZE = 1024 * 1024  # 1MB
    ALLOWED_EXTENSIONS = {".md", ".markdown"}

    def __init__(self, db: Session):
        """初始化服务"""
        self.db = db
        settings = get_settings()
        self.storage = LocalFileStorage(settings.UPLOAD_DIR)

    async def upload_markdown(
        self,
        filename: str,
        file_content: bytes
    ) -> KnowledgeSource:
        """
        上传 Markdown 文件

        流程：
        1. 校验文件名、扩展名、大小、编码
        2. 计算哈希 + 查重
        3. 上传到存储
        4. 写数据库
        5. 失败时删除已上传文件

        Args:
            filename: 文件名
            file_content: 文件内容（字节）

        Returns:
            KnowledgeSource 对象

        Raises:
            FileValidationError: 校验失败
            FileDuplicateError: 文件重复
            FileStorageError: 存储失败
        """
        # 1. 校验
        self._validate_filename(filename)
        self._validate_size(file_content)
        content_text = self._validate_encoding(file_content)

        # 2. 计算哈希 + 查重
        content_hash = self._calculate_hash(file_content)
        await self._check_duplicate(content_hash)

        # 3. 生成存储路径
        object_key = self.storage._generate_object_key(filename, content_hash)

        # 4. 上传到存储
        try:
            await self.storage.save(object_key, file_content)
        except Exception as e:
            raise FileStorageError(f"文件存储失败: {str(e)}")

        # 5. 写数据库
        now = datetime.now(timezone.utc)
        source = KnowledgeSource(
            id=uuid4(),
            name=filename,
            source_type="markdown",
            content_hash=content_hash,
            object_key=object_key,
            file_size=len(file_content),
            created_at=now,
            updated_at=now,
        )
        self.db.add(source)

        # 6. 提交事务（处理并发冲突）
        try:
            await asyncio.to_thread(self.db.commit)
        except IntegrityError:
            # 回滚数据库
            await asyncio.to_thread(self.db.rollback)

            # 删除已上传的文件
            try:
                await self.storage.delete(object_key)
            except Exception:
                pass  # 删除失败也不影响主流程

            # 再次检查是否并发插入了相同内容
            existing = await asyncio.to_thread(
                lambda: self.db.query(KnowledgeSource)
                .filter(KnowledgeSource.content_hash == content_hash)
                .first()
            )
            if existing:
                raise FileDuplicateError(
                    f"文件内容已存在（已有文件: {existing.name}）",
                    existing_filename=existing.name
                )
            raise FileStorageError("数据库写入冲突，请重试")

        # 7. 刷新对象
        await asyncio.to_thread(self.db.refresh, source)
        return source

    def _validate_filename(self, filename: str) -> None:
        """校验文件名和扩展名"""
        if not filename:
            raise FileValidationError("文件名为空")

        file_ext = Path(filename).suffix.lower()
        if not file_ext or file_ext not in self.ALLOWED_EXTENSIONS:
            raise FileValidationError(
                f"不支持的文件类型。仅支持 {', '.join(self.ALLOWED_EXTENSIONS)}"
            )

    def _validate_size(self, content: bytes) -> None:
        """校验文件大小"""
        size = len(content)
        if size == 0:
            raise FileValidationError("文件为空")
        if size > self.MAX_FILE_SIZE:
            raise FileValidationError(f"文件过大，最大支持 {self.MAX_FILE_SIZE // 1024 // 1024}MB")

    def _validate_encoding(self, content: bytes) -> str:
        """校验 UTF-8 编码，返回文本内容"""
        try:
            return content.decode("utf-8")
        except UnicodeDecodeError:
            raise FileValidationError("文件编码错误，请使用 UTF-8 编码")

    def _calculate_hash(self, content: bytes) -> str:
        """计算 SHA-256 哈希"""
        return hashlib.sha256(content).hexdigest()

    async def _check_duplicate(self, content_hash: str) -> None:
        """检查内容是否已存在（抛异常）"""
        existing = await asyncio.to_thread(
            lambda: self.db.query(KnowledgeSource)
            .filter(KnowledgeSource.content_hash == content_hash)
            .first()
        )
        if existing:
            raise FileDuplicateError(
                f"文件内容已存在（已有文件: {existing.name}）",
                existing_filename=existing.name
            )

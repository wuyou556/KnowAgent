import hashlib
import os
from uuid import uuid4
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.schemas.upload import MarkdownUploadResponse, ErrorResponse
from app.models.knowledge import KnowledgeSource

router = APIRouter(prefix="/upload", tags=["upload"])

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
CHUNK_SIZE = 1024 * 1024  # 1MB
ALLOWED_EXTENSIONS = {".md", ".markdown"}


@router.post(
    "/markdown",
    response_model=MarkdownUploadResponse,
    summary="上传 Markdown 文件",
    responses={
        400: {"model": dict, "description": "请求错误"},
        409: {"model": dict, "description": "文件已存在"},
        413: {"model": dict, "description": "文件过大"},
    }
)
async def upload_markdown(
    file: UploadFile = File(..., description="Markdown 文件"),
    db: Session = Depends(get_db)
):
    """
    上传 Markdown 文件并暂存到 knowledge_sources 表

    - 支持 .md 和 .markdown 扩展名
    - 文件大小限制 10MB
    - 分块读取，流式计算 SHA-256 哈希
    - 自动去重检测
    """

    # 1. 校验文件名
    if not file.filename:
        raise HTTPException(status_code=400, detail="文件名为空")

    # 2. 校验文件扩展名
    file_ext = os.path.splitext(file.filename)[1].lower()
    if not file_ext or file_ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件类型。仅支持 {', '.join(ALLOWED_EXTENSIONS)}"
        )

    # 3. 分块读取文件 + 流式哈希计算
    chunks = []
    hasher = hashlib.sha256()
    total_size = 0

    while chunk := await file.read(CHUNK_SIZE):
        total_size += len(chunk)
        if total_size > MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail="文件过大，最大支持 10MB")
        hasher.update(chunk)
        chunks.append(chunk)

    if total_size == 0:
        raise HTTPException(status_code=400, detail="文件为空")

    content_hash = hasher.hexdigest()
    content_bytes = b"".join(chunks)
    del chunks  # 释放内存

    # 4. 校验 UTF-8 编码
    try:
        content_text = content_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="文件编码错误，请使用 UTF-8 编码")

    # 5. 检查内容是否已存在
    existing = await run_in_threadpool(
        lambda: db.query(KnowledgeSource)
        .filter(KnowledgeSource.content_hash == content_hash)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"文件内容已存在（已有文件: {existing.name}）"
        )

    # 6. 创建数据库记录
    now = datetime.now(timezone.utc)
    source = KnowledgeSource(
        id=uuid4(),
        name=file.filename,
        source_type="markdown",
        content_hash=content_hash,
        original_content=content_text,
        created_at=now,
        updated_at=now,
    )
    db.add(source)

    # 7. 提交事务（处理并发冲突）
    def _commit():
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise

    try:
        await run_in_threadpool(_commit)
    except IntegrityError:
        # 再次检查是否并发插入了相同内容
        existing = await run_in_threadpool(
            lambda: db.query(KnowledgeSource)
            .filter(KnowledgeSource.content_hash == content_hash)
            .first()
        )
        if existing:
            raise HTTPException(
                status_code=409,
                detail=f"文件内容已存在（已有文件: {existing.name}）"
            )
        raise HTTPException(status_code=500, detail="数据库写入冲突，请重试")

    # 8. 返回响应
    return MarkdownUploadResponse(
        success=True,
        message="文件上传成功",
        source_id=source.id,
        filename=file.filename,
        size=total_size,
        content_hash=content_hash,
        created_at=source.created_at
    )

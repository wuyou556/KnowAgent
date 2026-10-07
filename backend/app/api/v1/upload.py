from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.upload import MarkdownUploadResponse
from app.services.knowledge_service import (
    KnowledgeService,
    KnowledgeServiceError,
)

router = APIRouter(prefix="/upload", tags=["upload"])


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
    - 自动去重检测
    """
    # 1. 验证文件名
    if not file.filename:
        raise HTTPException(status_code=400, detail="文件名为空")

    # 2. 检查文件大小（在读取前）
    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
    if file.size and file.size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"文件过大（{file.size / 1024 / 1024:.2f}MB），最大支持 10MB"
        )

    # 3. 读取文件内容
    content = await file.read()

    # 2. 调用 Service 处理业务逻辑
    service = KnowledgeService(db)

    try:
        source = await service.upload_markdown(
            filename=file.filename,
            file_content=content
        )
    except KnowledgeServiceError as e:
        # 业务异常转为 HTTP 响应
        raise HTTPException(status_code=e.status_code, detail=e.message)

    # 3. 返回响应
    return MarkdownUploadResponse(
        success=True,
        message="文件上传成功",
        source_id=source.id,
        filename=source.name,
        size=source.file_size,
        content_hash=source.content_hash,
        created_at=source.created_at
    )

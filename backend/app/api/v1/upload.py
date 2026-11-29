from app.api.v1.auth import get_current_user
from app.api.v1.upload_validation import validate_upload
from app.models.auth import User
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.upload import ErrorResponse, MarkdownUploadResponse
from app.services.knowledge_service import KnowledgeService

router = APIRouter(prefix="/upload", tags=["upload"])


@router.post(
    "/markdown",
    response_model=MarkdownUploadResponse,
    summary="上传 Markdown 文件",
    responses={
        400: {"model": ErrorResponse, "description": "文件名 / 类型 / 编码不合法"},
        409: {"model": ErrorResponse, "description": "文件内容已存在"},
        413: {"model": ErrorResponse, "description": "文件过大"},
        500: {"model": ErrorResponse, "description": "存储失败"},
    }
)
async def upload_markdown(
    request: Request,
    file: UploadFile = File(..., description="Markdown 文件"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    上传 Markdown 文件并暂存到 knowledge_sources 表

    - 支持 .md 和 .markdown 扩展名
    - 文件大小限制 10MB
    - 自动去重检测
    """
    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB

    # 1. 验证文件名
    if not file.filename:
        raise HTTPException(status_code=400, detail="文件名为空")

    # 2. Content-Length 预检（multipart 解析前）
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_FILE_SIZE + 1024:
        raise HTTPException(status_code=413, detail="文件过大")

    # 3. file.size 检查（读进内存前）
    if file.size and file.size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"文件过大（{file.size / 1024 / 1024:.2f}MB），最大支持 10MB",
        )

    # 4. 读取文件内容
    content = await file.read()

    # 5. 调用 Service
    service = KnowledgeService(db, user.id)
    error = validate_upload(service, file.filename, content)
    if error is not None:
        return error
    source = await service.upload_markdown(
        filename=file.filename,
        file_content=content,
    )

    # 6. 返回响应
    return MarkdownUploadResponse(
        success=True,
        message="文件上传成功",
        source_id=source.id,
        filename=source.name,
        size=source.file_size,
        content_hash=source.content_hash,
        created_at=source.created_at,
        parse_status=source.parse_status,
    )
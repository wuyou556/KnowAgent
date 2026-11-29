"""Agent 会话附件接口。"""
from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.v1.auth import get_current_user
from app.api.v1.upload_validation import validate_upload
from app.database import get_db
from app.models.auth import User
from app.models.knowledge import KnowledgeSource
from app.services.agent_attachment_service import AgentAttachmentService
from app.services.knowledge_service import KnowledgeService

router = APIRouter(prefix="/agent/sessions", tags=["聊天附件"])


class AttachmentResponse(BaseModel):
    id: UUID
    filename: str
    source_id: UUID | None
    status: str


def _response(db: Session, user_id: UUID, attachment) -> AttachmentResponse:
    source = db.get(KnowledgeSource, attachment.source_id) if attachment.source_id else None
    if source is not None and source.user_id != user_id:
        source = None
    return AttachmentResponse(id=attachment.id, filename=attachment.filename,
        source_id=source.id if source else None, status=source.parse_status if source else "uploaded")


@router.post("/{session_id}/attachments", response_model=AttachmentResponse, status_code=201)
async def upload_attachment(session_id: UUID, file: UploadFile = File(...),
                            db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    service = AgentAttachmentService(db, user.id, session_id)
    service._assert_session()
    content = await file.read(KnowledgeService.MAX_FILE_SIZE + 1)
    error = validate_upload(service.knowledge, file.filename or "", content)
    if error is not None:
        return error
    attachment = await service.upload(file.filename or "", content)
    return _response(db, user.id, attachment)


@router.get("/{session_id}/attachments", response_model=list[AttachmentResponse])
def list_attachments(session_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [_response(db, user.id, item) for item in AgentAttachmentService(db, user.id, session_id).list()]

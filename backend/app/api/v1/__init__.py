from fastapi import APIRouter, Depends
from app.api.v1 import auth, upload, sources, knowledge_points, chat, agent_attachments
from app.api.v1.auth import get_current_user

api_router = APIRouter()

api_router.include_router(auth.router)
api_router.include_router(upload.router, dependencies=[Depends(get_current_user)])
api_router.include_router(sources.router, dependencies=[Depends(get_current_user)])
api_router.include_router(knowledge_points.router, dependencies=[Depends(get_current_user)])
api_router.include_router(chat.router, dependencies=[Depends(get_current_user)])
api_router.include_router(agent_attachments.router, dependencies=[Depends(get_current_user)])

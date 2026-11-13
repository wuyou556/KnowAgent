from fastapi import APIRouter
from app.api.v1 import upload, sources, knowledge_points, chat

api_router = APIRouter()

api_router.include_router(upload.router)
api_router.include_router(sources.router)
api_router.include_router(knowledge_points.router)
api_router.include_router(chat.router)
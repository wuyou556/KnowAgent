from fastapi import APIRouter, Depends
from app.api.v1 import auth, knowledge_points, chat
from app.api.v1.auth import get_current_user

api_router = APIRouter()

api_router.include_router(auth.router)
api_router.include_router(knowledge_points.router, dependencies=[Depends(get_current_user)])
api_router.include_router(chat.router, dependencies=[Depends(get_current_user)])

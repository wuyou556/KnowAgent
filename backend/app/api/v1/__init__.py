from fastapi import APIRouter
from app.api.v1 import upload, sources

api_router = APIRouter()

api_router.include_router(upload.router)
api_router.include_router(sources.router)

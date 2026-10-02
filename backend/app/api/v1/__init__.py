from fastapi import APIRouter
from app.api.v1 import upload

api_router = APIRouter()

api_router.include_router(upload.router)

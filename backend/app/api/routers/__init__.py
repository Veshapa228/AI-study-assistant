"""API routers, combined into a single router mounted under ``/api/v1``."""

from fastapi import APIRouter

from app.api.routers import account, admin, auth, conversations, documents, health, subjects

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(account.router)
api_router.include_router(admin.router)
api_router.include_router(subjects.router)
api_router.include_router(documents.router)
api_router.include_router(conversations.router)

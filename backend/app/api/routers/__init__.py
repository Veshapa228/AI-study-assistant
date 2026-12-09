"""API routers, combined into a single router mounted under ``/api/v1``."""

from fastapi import APIRouter

from app.api.routers import health

api_router = APIRouter()
api_router.include_router(health.router)

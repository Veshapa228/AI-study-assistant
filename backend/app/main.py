"""Application factory.

Run in development (from the project root):
    uv run uvicorn app.main:create_app --factory --app-dir backend --reload
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_exception_handlers
from app.api.middleware import RequestIdMiddleware
from app.api.routers import api_router
from app.config.logging import configure_logging
from app.config.settings import Settings, get_settings
from app.data.db import Database

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application.

    Args:
        settings: Configuration to use. Defaults to settings loaded from the environment;
            tests pass their own instance.

    Returns:
        A fully configured application with routers, middleware and error handlers.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    database = Database(
        settings.database_url.get_secret_value(),
        connect_timeout_seconds=settings.database_connect_timeout_seconds,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info("Starting %s (environment: %s)", settings.app_name, settings.app_env)
        yield
        database.dispose()
        logger.info("Shutdown complete")

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url="/docs",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.database = database

    register_exception_handlers(app)
    app.add_middleware(RequestIdMiddleware)
    app.include_router(api_router, prefix=API_PREFIX)
    return app

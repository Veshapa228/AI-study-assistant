"""Application factory: API under /api/v1, frontend files from frontend/ at /.

Run in development (from the project root):
    uv run uvicorn app.main:create_app --factory --app-dir backend --reload
"""

import logging
import mimetypes
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.ai.chat import create_chat_client
from app.ai.embeddings import create_embedding_client
from app.ai.web_search import create_web_search_client
from app.api.errors import register_exception_handlers
from app.api.middleware import RequestIdMiddleware, SecurityHeadersMiddleware
from app.api.routers import api_router, mcp, oauth
from app.config.logging import configure_logging
from app.config.settings import Settings, get_settings
from app.data.db import Database
from app.documents.storage import LocalFileStorage
from app.email.sender import MemoryEmailSender, SmtpEmailSender
from app.security.rate_limit import InMemoryRateLimiter

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

# Python reads MIME types from the Windows registry, where ".js" is sometimes "text/plain";
# browsers refuse to run ES modules served with a wrong type.
for _extension, _mime_type in {
    ".js": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}.items():
    mimetypes.add_type(_mime_type, _extension)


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
    # Tests use MemoryEmailSender so they never need a real SMTP server.
    mailer = MemoryEmailSender() if settings.app_env == "test" else SmtpEmailSender(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info("Starting %s (environment: %s)", settings.app_name, settings.app_env)
        if settings.app_env == "production" and "@resend.dev" in settings.email_from.lower():
            # Resend's testing sender only delivers to the Resend account owner's address, so
            # every other user would fail to register.
            logger.warning(
                "EMAIL_FROM uses Resend's testing sender (resend.dev): verification emails "
                "reach only the Resend account owner. Verify a domain in Resend and use it."
            )
        yield
        database.dispose()
        logger.info("Shutdown complete")

    # Hide the interactive schema in production (SEC-01): it maps every route including admin.
    docs_enabled = not settings.is_production
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        openapi_url=f"{API_PREFIX}/openapi.json" if docs_enabled else None,
        docs_url="/docs" if docs_enabled else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.database = database
    app.state.mailer = mailer
    app.state.storage = LocalFileStorage(settings.uploads_root)
    app.state.embeddings = create_embedding_client(settings)
    app.state.chat = create_chat_client(settings)
    app.state.web_search = create_web_search_client(settings)
    app.state.rate_limiter = InMemoryRateLimiter()
    app.state.upload_gate = threading.BoundedSemaphore(settings.document_upload_max_concurrent)

    register_exception_handlers(app)
    app.add_middleware(
        SecurityHeadersMiddleware, enable_hsts=settings.is_production, api_prefix=API_PREFIX
    )
    app.add_middleware(RequestIdMiddleware)
    app.include_router(api_router, prefix=API_PREFIX)
    # Apps connecting through MCP expect OAuth discovery and /mcp at the site root.
    app.include_router(oauth.public_router)
    app.include_router(mcp.router)

    # Mounted last: API routes take precedence, every other path is looked up in frontend/.
    if FRONTEND_DIR.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    else:
        logger.warning("Frontend directory not found; serving the API only")
    return app

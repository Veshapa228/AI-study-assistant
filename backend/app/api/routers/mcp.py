"""The MCP endpoint (Streamable HTTP, JSON answers only) at /mcp.

Apps authenticate with an OAuth bearer token from /oauth/token. Without one, the 401 answer
points them to the protected-resource metadata so they can start the sign-in on their own.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.dependencies import DbSessionDep, SettingsDep
from app.application.mcp_server import PARSE_ERROR, McpContext, error_response, handle_message
from app.application.oauth import SCOPE, OAuthService
from app.config.settings import Settings
from app.security.rate_limit import InMemoryRateLimiter, enforce_rate_limit

router = APIRouter(tags=["mcp"])

CALLS_PER_MINUTE = 120
MAX_BODY_BYTES = 1_000_000


def _unauthorized(service: OAuthService, *, invalid: bool) -> Response:
    metadata = f"{service.issuer}/.well-known/oauth-protected-resource/mcp"
    challenge = f'Bearer resource_metadata="{metadata}", scope="{SCOPE}"'
    if invalid:
        challenge += ', error="invalid_token"'
    return JSONResponse(
        {"error": "invalid_token" if invalid else "unauthorized"},
        status_code=status.HTTP_401_UNAUTHORIZED,
        headers={"WWW-Authenticate": challenge},
    )


@router.post("/mcp", include_in_schema=False)
async def mcp_endpoint(request: Request, session: DbSessionDep, settings: SettingsDep) -> Response:
    body = await request.body()
    # The database work is synchronous: keep it off the event loop.
    return await run_in_threadpool(_answer, request, session, settings, body)


def _answer(request: Request, session: Session, settings: Settings, body: bytes) -> Response:
    service = OAuthService(session, settings)
    header = request.headers.get("authorization", "")
    scheme, _, raw_token = header.partition(" ")
    if scheme.lower() != "bearer" or not raw_token.strip():
        return _unauthorized(service, invalid=False)
    authenticated = service.authenticate(raw_token.strip())
    if authenticated is None:
        return _unauthorized(service, invalid=True)
    user, _grant = authenticated
    session.commit()  # remember when the app was last used

    limiter: InMemoryRateLimiter = request.app.state.rate_limiter
    enforce_rate_limit(
        limiter, key=f"mcp:user:{user.id}", limit=CALLS_PER_MINUTE, window_seconds=60
    )

    if len(body) > MAX_BODY_BYTES:
        return JSONResponse(
            error_response(None, PARSE_ERROR, "Message too large."), status_code=413
        )
    try:
        message = json.loads(body)
    except ValueError:
        return JSONResponse(error_response(None, PARSE_ERROR, "Invalid JSON."), status_code=400)

    ctx = McpContext(
        session=session,
        settings=settings,
        embeddings=request.app.state.embeddings,
        chat=request.app.state.chat,
        user=user,
    )
    answer = handle_message(ctx, message)
    session.commit()
    if answer is None:
        return Response(status_code=status.HTTP_202_ACCEPTED)
    return JSONResponse(answer)


@router.get("/mcp", include_in_schema=False)
@router.delete("/mcp", include_in_schema=False)
def mcp_no_stream() -> Response:
    """No server-to-app stream and no sessions: every answer comes back on its POST."""
    return Response(status_code=status.HTTP_405_METHOD_NOT_ALLOWED, headers={"Allow": "POST"})

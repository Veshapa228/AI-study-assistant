"""OAuth for apps connecting to the MCP server.

``public_router`` holds the addresses apps call themselves (served at the site root, as the
MCP authorization spec expects). ``router`` is the signed-in API behind the approval page and
Settings → Connected apps.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentAuthDep, DbSessionDep, SettingsDep
from app.application.oauth import SCOPE, OAuthError, OAuthService, redirect_host
from app.config.settings import Settings
from app.security.rate_limit import InMemoryRateLimiter, client_ip, enforce_rate_limit

public_router = APIRouter(tags=["oauth"])
router = APIRouter(prefix="/oauth", tags=["oauth"])

REGISTRATIONS_PER_HOUR = 30
TOKEN_REQUESTS_PER_MINUTE = 60
_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
# The parameters an app sends to /oauth/authorize that the approval page passes back.
_REQUEST_KEYS = (
    "response_type",
    "client_id",
    "redirect_uri",
    "code_challenge",
    "code_challenge_method",
    "state",
    "scope",
    "resource",
)


def _limiter(request: Request) -> InMemoryRateLimiter:
    limiter: InMemoryRateLimiter = request.app.state.rate_limiter
    return limiter


def _oauth_error(exc: OAuthError) -> JSONResponse:
    return JSONResponse(
        {"error": exc.error, "error_description": exc.description},
        status_code=exc.status_code,
        headers=_NO_STORE,
    )


# --- discovery -------------------------------------------------------------------------------


def _protected_resource(service: OAuthService) -> dict[str, Any]:
    return {
        "resource": service.resource,
        "authorization_servers": [service.issuer],
        "scopes_supported": [SCOPE],
        "bearer_methods_supported": ["header"],
        "resource_name": "GiLu",
    }


@public_router.get("/.well-known/oauth-protected-resource", include_in_schema=False)
@public_router.get("/.well-known/oauth-protected-resource/mcp", include_in_schema=False)
def protected_resource_metadata(session: DbSessionDep, settings: SettingsDep) -> dict[str, Any]:
    """RFC 9728: where apps learn which server signs them in for /mcp."""
    return _protected_resource(OAuthService(session, settings))


@public_router.get("/.well-known/oauth-authorization-server", include_in_schema=False)
@public_router.get("/.well-known/openid-configuration", include_in_schema=False)
def authorization_server_metadata(session: DbSessionDep, settings: SettingsDep) -> dict[str, Any]:
    """RFC 8414: the addresses and options of GiLu's sign-in for apps."""
    issuer = OAuthService(session, settings).issuer
    return {
        "issuer": issuer,
        "authorization_endpoint": f"{issuer}/oauth/authorize",
        "token_endpoint": f"{issuer}/oauth/token",
        "registration_endpoint": f"{issuer}/oauth/register",
        "scopes_supported": [SCOPE],
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none"],
        "code_challenge_methods_supported": ["S256"],
        "authorization_response_iss_parameter_supported": True,
        "service_documentation": f"{issuer}/settings.html#apps",
    }


# --- registration, approval, tokens ------------------------------------------------------------


@public_router.post("/oauth/register", include_in_schema=False)
async def register_client(
    request: Request, session: DbSessionDep, settings: SettingsDep
) -> JSONResponse:
    """RFC 7591 dynamic client registration; every app is a public client using PKCE."""
    try:
        body = await request.json()
    except ValueError:
        return _oauth_error(OAuthError("invalid_client_metadata", "Send JSON."))
    return await run_in_threadpool(_register, request, session, settings, body)


def _register(request: Request, session: Session, settings: Settings, body: object) -> JSONResponse:
    ip = client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)
    enforce_rate_limit(
        _limiter(request),
        key=f"oauth:register:ip:{ip}",
        limit=REGISTRATIONS_PER_HOUR,
        window_seconds=3600,
    )
    if not isinstance(body, dict):
        return _oauth_error(OAuthError("invalid_client_metadata", "Send a JSON object."))
    try:
        client = OAuthService(session, settings).register_client(
            redirect_uris=body.get("redirect_uris"), client_name=body.get("client_name")
        )
    except OAuthError as exc:
        return _oauth_error(exc)
    session.commit()
    return JSONResponse(
        {
            "client_id": client.client_id,
            "client_id_issued_at": int(client.created_at.timestamp()),
            "client_name": client.client_name,
            "redirect_uris": client.redirect_uris,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": SCOPE,
        },
        status_code=status.HTTP_201_CREATED,
        headers=_NO_STORE,
    )


@public_router.get("/oauth/authorize", include_in_schema=False)
def authorize(request: Request) -> RedirectResponse:
    """Send the person to the approval page; it signs them in first if needed."""
    params = {
        key: request.query_params[key] for key in _REQUEST_KEYS if key in request.query_params
    }
    return RedirectResponse(f"/connect.html?{urlencode(params)}", status_code=302)


@public_router.post("/oauth/token", include_in_schema=False)
def token(
    request: Request,
    session: DbSessionDep,
    settings: SettingsDep,
    grant_type: Annotated[str, Form()] = "",
    client_id: Annotated[str, Form()] = "",
    code: Annotated[str, Form()] = "",
    redirect_uri: Annotated[str | None, Form()] = None,
    code_verifier: Annotated[str, Form()] = "",
    refresh_token: Annotated[str, Form()] = "",
) -> JSONResponse:
    ip = client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)
    enforce_rate_limit(
        _limiter(request),
        key=f"oauth:token:ip:{ip}",
        limit=TOKEN_REQUESTS_PER_MINUTE,
        window_seconds=60,
    )
    service = OAuthService(session, settings)
    try:
        if not client_id:
            raise OAuthError("invalid_client", "client_id is required.", status_code=401)
        if grant_type == "authorization_code":
            issued = service.exchange_code(
                client_id=client_id,
                code=code,
                redirect_uri=redirect_uri,
                code_verifier=code_verifier,
            )
        elif grant_type == "refresh_token":
            issued = service.refresh(client_id=client_id, refresh_token=refresh_token)
        else:
            raise OAuthError("unsupported_grant_type", "Use authorization_code or refresh_token.")
    except OAuthError as exc:
        session.commit()  # a used code stays used even when the exchange fails
        return _oauth_error(exc)
    session.commit()
    return JSONResponse(
        {
            "access_token": issued.access_token,
            "token_type": "Bearer",
            "expires_in": issued.expires_in,
            "refresh_token": issued.refresh_token,
            "scope": issued.scope,
        },
        headers=_NO_STORE,
    )


# --- signed-in API: approval page and Settings → Connected apps -------------------------------


class AuthorizationIn(BaseModel):
    params: dict[str, str]


class AuthorizationOut(BaseModel):
    client_name: str
    redirect_host: str


class RedirectOut(BaseModel):
    redirect_to: str


class ConnectionOut(BaseModel):
    id: uuid.UUID
    client_name: str
    connected_at: str
    last_used_at: str | None


class ConnectionsOut(BaseModel):
    items: list[ConnectionOut]
    mcp_url: str


def _params(body: AuthorizationIn) -> dict[str, str]:
    return {key: body.params[key] for key in _REQUEST_KEYS if key in body.params}


@router.post("/authorization", response_model=AuthorizationOut)
def check_authorization(
    body: AuthorizationIn, auth: CurrentAuthDep, session: DbSessionDep, settings: SettingsDep
) -> AuthorizationOut | JSONResponse:
    """What the approval page shows: which app asks, and where the answer goes."""
    del auth
    try:
        request = OAuthService(session, settings).check_request(_params(body))
    except OAuthError as exc:
        return _oauth_error(exc)
    return AuthorizationOut(
        client_name=request.client.client_name, redirect_host=redirect_host(request.redirect_uri)
    )


@router.post("/authorization/approve", response_model=RedirectOut)
def approve(
    body: AuthorizationIn, auth: CurrentAuthDep, session: DbSessionDep, settings: SettingsDep
) -> RedirectOut | JSONResponse:
    try:
        target = OAuthService(session, settings).approve(auth.user, _params(body))
    except OAuthError as exc:
        return _oauth_error(exc)
    session.commit()
    return RedirectOut(redirect_to=target)


@router.post("/authorization/deny", response_model=RedirectOut)
def deny(
    body: AuthorizationIn, auth: CurrentAuthDep, session: DbSessionDep, settings: SettingsDep
) -> RedirectOut | JSONResponse:
    del auth
    try:
        target = OAuthService(session, settings).deny(_params(body))
    except OAuthError as exc:
        return _oauth_error(exc)
    return RedirectOut(redirect_to=target)


@router.get("/connections", response_model=ConnectionsOut)
def list_connections(
    auth: CurrentAuthDep, session: DbSessionDep, settings: SettingsDep
) -> ConnectionsOut:
    service = OAuthService(session, settings)
    return ConnectionsOut(
        mcp_url=service.resource,
        items=[
            ConnectionOut(
                id=item.grant.id,
                client_name=item.client_name,
                connected_at=item.grant.created_at.isoformat(),
                last_used_at=item.grant.last_used_at.isoformat()
                if item.grant.last_used_at
                else None,
            )
            for item in service.connections(auth.user)
        ],
    )


@router.delete("/connections/{grant_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(
    grant_id: uuid.UUID, auth: CurrentAuthDep, session: DbSessionDep, settings: SettingsDep
) -> Response:
    OAuthService(session, settings).disconnect(auth.user, grant_id)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

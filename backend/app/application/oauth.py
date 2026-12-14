"""OAuth 2.1 for apps that connect to the MCP server (MCP authorization spec, RFC 6749/7591/7636).

Apps register themselves, send the person to GiLu to approve, and exchange the one-time code
(with PKCE S256) for an access token and a refresh token. Only hashes are stored.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode, urlsplit

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.application.auth import is_banned
from app.config.settings import Settings
from app.data.models.oauth import OAuthClient, OAuthCode, OAuthGrant, OAuthToken
from app.data.models.user import User
from app.domain.exceptions import NotFoundError
from app.security.tokens import generate_token, hash_token

SCOPE = "study"
CODE_LIFETIME = timedelta(minutes=5)
ACCESS_LIFETIME = timedelta(hours=1)
REFRESH_LIFETIME = timedelta(days=30)
_LAST_USED_STEP = timedelta(minutes=5)

_MAX_REDIRECT_URIS = 10
_MAX_URI_LENGTH = 2000
_MAX_STATE_LENGTH = 1000
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]", "::1"})
# Custom schemes are how desktop apps (for example cursor://) receive the code.
_CUSTOM_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*$")
_FORBIDDEN_SCHEMES = frozenset(
    {"http", "javascript", "data", "file", "vbscript", "about", "blob", "ws", "wss", "ftp"}
)
_VERIFIER = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")
_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43,128}$")


class OAuthError(Exception):
    """An OAuth protocol error (RFC 6749 section 5.2), returned as JSON to the app."""

    def __init__(self, error: str, description: str, *, status_code: int = 400) -> None:
        super().__init__(description)
        self.error = error
        self.description = description
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class AuthorizationRequest:
    """A checked request to connect an app, ready to show on the approval page."""

    client: OAuthClient
    redirect_uri: str
    code_challenge: str
    state: str | None
    scope: str


@dataclass(frozen=True, slots=True)
class IssuedTokens:
    access_token: str
    refresh_token: str
    expires_in: int
    scope: str


@dataclass(frozen=True, slots=True)
class Connection:
    grant: OAuthGrant
    client_name: str


def _now() -> datetime:
    return datetime.now(UTC)


def _is_loopback_http(uri: str) -> bool:
    parts = urlsplit(uri)
    return parts.scheme == "http" and (parts.hostname or "") in _LOOPBACK_HOSTS


def valid_redirect_uri(uri: object) -> bool:
    """https, http on this computer (loopback), or an app's own scheme; never a fragment."""
    if not isinstance(uri, str) or not uri or len(uri) > _MAX_URI_LENGTH:
        return False
    try:
        parts = urlsplit(uri)
    except ValueError:
        return False
    if parts.fragment or any(ch.isspace() for ch in uri):
        return False
    scheme = parts.scheme.lower()
    if scheme == "https":
        return bool(parts.hostname)
    if scheme == "http":
        return _is_loopback_http(uri)
    return bool(_CUSTOM_SCHEME.match(scheme)) and scheme not in _FORBIDDEN_SCHEMES


def _redirect_matches(registered: str, given: str) -> bool:
    if registered == given:
        return True
    # RFC 8252 7.3: a loopback redirect may use any port.
    if _is_loopback_http(registered) and _is_loopback_http(given):
        a, b = urlsplit(registered), urlsplit(given)
        return (a.hostname, a.path, a.query) == (b.hostname, b.path, b.query)
    return False


def pkce_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def redirect_host(uri: str) -> str:
    """What the approval page shows as the destination, e.g. ``claude.ai``."""
    parts = urlsplit(uri)
    return parts.hostname or f"{parts.scheme}:"


class OAuthService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    # --- addresses -----------------------------------------------------------------------

    @property
    def issuer(self) -> str:
        return self._settings.app_origin.rstrip("/")

    @property
    def resource(self) -> str:
        return f"{self.issuer}/mcp"

    # --- registration (RFC 7591) -----------------------------------------------------------

    def register_client(self, *, redirect_uris: object, client_name: object) -> OAuthClient:
        if not isinstance(redirect_uris, list) or not redirect_uris:
            raise OAuthError("invalid_redirect_uri", "redirect_uris must be a non-empty list.")
        if len(redirect_uris) > _MAX_REDIRECT_URIS:
            raise OAuthError("invalid_redirect_uri", "Too many redirect_uris.")
        for uri in redirect_uris:
            if not valid_redirect_uri(uri):
                raise OAuthError(
                    "invalid_redirect_uri",
                    "Each redirect URI must use https, a loopback http address, "
                    "or an app scheme, without a fragment.",
                )
        name = " ".join(client_name.split())[:100] if isinstance(client_name, str) else ""
        client = OAuthClient(
            client_id=generate_token(),
            client_name=name or "An app",
            redirect_uris=list(redirect_uris),
        )
        self._session.add(client)
        self._session.flush()
        return client

    def _client(self, client_id: str | None) -> OAuthClient | None:
        if not client_id or len(client_id) > 64:
            return None
        return self._session.scalar(select(OAuthClient).where(OAuthClient.client_id == client_id))

    # --- approval ----------------------------------------------------------------------------

    def check_request(self, params: dict[str, str]) -> AuthorizationRequest:
        """Validate the app's request. Errors are shown to the person, never redirected."""
        client = self._client(params.get("client_id"))
        if client is None:
            raise OAuthError("invalid_client", "This app is not registered with GiLu.")
        uris = [str(uri) for uri in client.redirect_uris]
        given = params.get("redirect_uri")
        if not given:
            if len(uris) != 1:
                raise OAuthError("invalid_request", "redirect_uri is required.")
            given = uris[0]
        if not any(_redirect_matches(uri, given) for uri in uris):
            raise OAuthError("invalid_request", "redirect_uri does not match this app.")
        if params.get("response_type") != "code":
            raise OAuthError("unsupported_response_type", "Only response_type=code is supported.")
        challenge = params.get("code_challenge", "")
        if params.get("code_challenge_method") != "S256" or not _CHALLENGE.match(challenge):
            raise OAuthError("invalid_request", "PKCE with code_challenge_method=S256 is required.")
        scopes = set((params.get("scope") or SCOPE).split())
        if not scopes <= {SCOPE}:
            raise OAuthError("invalid_scope", f"The only scope is '{SCOPE}'.")
        resource = params.get("resource")
        if resource and resource.rstrip("/") not in {self.resource, self.issuer}:
            raise OAuthError("invalid_target", "This server only issues tokens for its MCP server.")
        state = params.get("state")
        if state is not None and len(state) > _MAX_STATE_LENGTH:
            raise OAuthError("invalid_request", "state is too long.")
        return AuthorizationRequest(
            client=client, redirect_uri=given, code_challenge=challenge, state=state, scope=SCOPE
        )

    def _back_to_app(self, request: AuthorizationRequest, values: dict[str, str]) -> str:
        if request.state is not None:
            values["state"] = request.state
        values["iss"] = self.issuer
        separator = "&" if "?" in request.redirect_uri else "?"
        return f"{request.redirect_uri}{separator}{urlencode(values)}"

    def approve(self, user: User, params: dict[str, str]) -> str:
        """Record the person's approval and return where to send them, with a one-time code."""
        request = self.check_request(params)
        grant = self._session.scalar(
            select(OAuthGrant).where(
                OAuthGrant.user_id == user.id, OAuthGrant.client_ref == request.client.id
            )
        )
        if grant is None:
            grant = OAuthGrant(user_id=user.id, client_ref=request.client.id, scope=request.scope)
            self._session.add(grant)
            self._session.flush()
        code = generate_token()
        self._session.add(
            OAuthCode(
                code_hash=hash_token(code),
                grant_id=grant.id,
                redirect_uri=request.redirect_uri,
                code_challenge=request.code_challenge,
                expires_at=_now() + CODE_LIFETIME,
            )
        )
        return self._back_to_app(request, {"code": code})

    def deny(self, params: dict[str, str]) -> str:
        request = self.check_request(params)
        return self._back_to_app(
            request,
            {"error": "access_denied", "error_description": "The person declined access."},
        )

    # --- token endpoint ----------------------------------------------------------------------

    def _issue(self, grant: OAuthGrant) -> IssuedTokens:
        now = _now()
        self._session.execute(
            delete(OAuthToken).where(OAuthToken.grant_id == grant.id, OAuthToken.expires_at < now)
        )
        access, refresh = generate_token(), generate_token()
        self._session.add_all(
            [
                OAuthToken(
                    token_hash=hash_token(access),
                    grant_id=grant.id,
                    kind="access",
                    expires_at=now + ACCESS_LIFETIME,
                ),
                OAuthToken(
                    token_hash=hash_token(refresh),
                    grant_id=grant.id,
                    kind="refresh",
                    expires_at=now + REFRESH_LIFETIME,
                ),
            ]
        )
        return IssuedTokens(
            access_token=access,
            refresh_token=refresh,
            expires_in=int(ACCESS_LIFETIME.total_seconds()),
            scope=grant.scope,
        )

    def _grant_for_client(self, grant_id: uuid.UUID, client_id: str) -> OAuthGrant:
        grant = self._session.get(OAuthGrant, grant_id)
        client = self._client(client_id)
        if grant is None or client is None or grant.client_ref != client.id:
            raise OAuthError("invalid_grant", "The code or token does not belong to this app.")
        user = self._session.get(User, grant.user_id)
        if user is None or not user.is_active or is_banned(user, _now()):
            raise OAuthError("invalid_grant", "This GiLu account cannot be used right now.")
        return grant

    def exchange_code(
        self, *, client_id: str, code: str, redirect_uri: str | None, code_verifier: str
    ) -> IssuedTokens:
        if not _VERIFIER.match(code_verifier):
            raise OAuthError("invalid_request", "code_verifier is missing or malformed.")
        stored = self._session.get(OAuthCode, hash_token(code)) if code else None
        if stored is None:
            raise OAuthError("invalid_grant", "The code is unknown or was already used.")
        # One use only, whatever happens next.
        self._session.delete(stored)
        self._session.flush()
        if stored.expires_at < _now():
            raise OAuthError("invalid_grant", "The code has expired.")
        if redirect_uri is not None and redirect_uri != stored.redirect_uri:
            raise OAuthError("invalid_grant", "redirect_uri does not match the request.")
        if not hmac.compare_digest(pkce_s256(code_verifier), stored.code_challenge):
            raise OAuthError("invalid_grant", "code_verifier does not match the code_challenge.")
        grant = self._grant_for_client(stored.grant_id, client_id)
        return self._issue(grant)

    def refresh(self, *, client_id: str, refresh_token: str) -> IssuedTokens:
        stored = self._session.get(OAuthToken, hash_token(refresh_token)) if refresh_token else None
        if stored is None or stored.kind != "refresh" or stored.expires_at < _now():
            raise OAuthError("invalid_grant", "The refresh token is unknown or has expired.")
        grant = self._grant_for_client(stored.grant_id, client_id)
        self._session.delete(stored)  # rotation: every refresh token works once
        return self._issue(grant)

    # --- MCP requests ------------------------------------------------------------------------

    def authenticate(self, raw_token: str) -> tuple[User, OAuthGrant] | None:
        """The person and approval behind a bearer access token, or None."""
        if not raw_token:
            return None
        now = _now()
        stored = self._session.get(OAuthToken, hash_token(raw_token))
        if stored is None or stored.kind != "access" or stored.expires_at < now:
            return None
        grant = self._session.get(OAuthGrant, stored.grant_id)
        if grant is None:
            return None
        user = self._session.get(User, grant.user_id)
        if user is None or not user.is_active or is_banned(user, now):
            return None
        if grant.last_used_at is None or grant.last_used_at < now - _LAST_USED_STEP:
            grant.last_used_at = now
        return user, grant

    # --- Settings → Connected apps --------------------------------------------------------

    def connections(self, user: User) -> list[Connection]:
        rows = self._session.execute(
            select(OAuthGrant, OAuthClient.client_name)
            .join(OAuthClient, OAuthClient.id == OAuthGrant.client_ref)
            .where(OAuthGrant.user_id == user.id)
            .order_by(OAuthGrant.created_at.desc())
        ).all()
        return [Connection(grant=grant, client_name=name) for grant, name in rows]

    def disconnect(self, user: User, grant_id: uuid.UUID) -> None:
        grant = self._session.get(OAuthGrant, grant_id)
        if grant is None or grant.user_id != user.id:
            raise NotFoundError("Connection not found.")
        self._session.delete(grant)  # its codes and tokens go with it (ON DELETE CASCADE)

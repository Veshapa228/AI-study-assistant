"""Auth cookie helpers must clear with the same flags used when setting."""

from starlette.responses import Response

from app.api.auth_http import clear_auth_cookies, set_auth_cookies
from app.config.settings import Settings
from app.security.cookies import HOST_CSRF_COOKIE, HOST_SESSION_COOKIE
from tests.conftest import UNREACHABLE_DATABASE_URL
from tests.test_settings import _production_settings


def test_clear_auth_cookies_matches_secure_host_prefix_in_production() -> None:
    settings = _production_settings()
    response = Response()
    set_auth_cookies(
        response,
        settings=settings,
        session_token="session-token-value",
        csrf_token="csrf-token-value",
    )
    clear_auth_cookies(response, settings)

    # Starlette encodes deletions as Set-Cookie with Max-Age=0 / expires.
    set_cookie_headers = response.headers.getlist("set-cookie")
    joined = "\n".join(set_cookie_headers)
    assert HOST_SESSION_COOKIE in joined
    assert HOST_CSRF_COOKIE in joined
    assert "Secure" in joined
    assert "Max-Age=0" in joined or "max-age=0" in joined.lower()


def test_clear_auth_cookies_in_test_env_omits_secure() -> None:
    settings = Settings(_env_file=None, app_env="test", database_url=UNREACHABLE_DATABASE_URL)
    response = Response()
    clear_auth_cookies(response, settings)
    joined = "\n".join(response.headers.getlist("set-cookie"))
    assert "session=" in joined
    assert "Secure" not in joined

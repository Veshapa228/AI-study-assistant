"""Browser security and caching headers."""

from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.main import create_app


def test_pages_get_a_strict_content_security_policy(client: TestClient) -> None:
    response = client.get("/")

    policy = response.headers["content-security-policy"]
    assert "default-src 'self'" in policy
    assert "script-src 'self'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "unsafe-inline" not in policy


def test_common_security_headers_are_present(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "same-origin"


def test_api_responses_are_never_cached(client: TestClient) -> None:
    assert client.get("/api/v1/health").headers["cache-control"] == "no-store"


def test_frontend_files_are_revalidated(client: TestClient) -> None:
    assert client.get("/css/base.css").headers["cache-control"] == "no-cache"


def test_api_docs_are_exempt_from_the_content_security_policy(client: TestClient) -> None:
    """Swagger UI needs a CDN and inline scripts; only the docs page is exempt."""
    response = client.get("/docs")

    assert response.status_code == 200
    assert "content-security-policy" not in response.headers


def test_hsts_is_sent_only_in_production(settings: Settings) -> None:
    with TestClient(create_app(settings)) as development_client:
        assert "strict-transport-security" not in development_client.get("/").headers

    # model_copy skips validators; enough to exercise the HSTS middleware flag.
    production = settings.model_copy(
        update={
            "app_env": "production",
            "embedding_provider": "fake",
            "chat_provider": "fake",
            "web_search_provider": "fake",
            "trust_proxy_headers": True,
        }
    )
    with TestClient(create_app(production)) as production_client:
        assert "strict-transport-security" in production_client.get("/").headers
        assert production_client.get("/docs").status_code == 404

"""The backend serves the frontend files without breaking the API."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_i18n_exports_detect_language() -> None:
    """Auth pages import detectLanguage; a missing export breaks register/login modules."""
    source = (PROJECT_ROOT / "frontend/js/i18n/index.js").read_text(encoding="utf-8")
    assert "export function detectLanguage" in source


def test_root_serves_the_home_page(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert '<main id="main"' in response.text


@pytest.mark.parametrize(
    ("path", "content_type"),
    [
        ("/css/tokens.css", "text/css"),
        ("/js/pages/home.js", "text/javascript"),
        ("/assets/icons.svg", "image/svg+xml"),
        ("/assets/fonts/noto-sans-georgian-georgian.woff2", "font/woff2"),
    ],
)
def test_static_files_have_correct_content_types(
    client: TestClient, path: str, content_type: str
) -> None:
    """Browsers refuse to run ES modules served with a wrong content type."""
    response = client.get(path)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(content_type)


def test_unknown_api_path_still_returns_json_error(client: TestClient) -> None:
    response = client.get("/api/v1/not-a-real-endpoint")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_files_outside_frontend_cannot_be_read(client: TestClient) -> None:
    """Path traversal must not expose backend code or configuration."""
    for path in ("/../backend/app/main.py", "/%2e%2e/pyproject.toml", "/..%2f.env"):
        response = client.get(path)
        assert response.status_code == 404, path


def test_unknown_page_shows_the_friendly_not_found_page(client: TestClient) -> None:
    response = client.get("/no-such-page.html", headers={"accept": "text/html"})

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("text/html")
    assert 'data-i18n="notFound.title"' in response.text
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    # Machine requests and API paths keep the JSON error, even when they accept HTML.
    assert client.get("/no-such-file.js").json()["error"]["code"] == "NOT_FOUND"
    api = client.get("/api/v1/not-a-real-endpoint", headers={"accept": "text/html"})
    assert api.json()["error"]["code"] == "NOT_FOUND"

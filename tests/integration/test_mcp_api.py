"""Connecting an app to the MCP server: OAuth with PKCE, then MCP tool calls as the person."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.integration.test_documents_api import UserClient
from tests.integration.test_social_api import ORIGIN, _user
from tests.integration.test_social_api import app as app  # noqa: F401  (fixture)
from tests.integration.test_social_api import uploads_root as uploads_root  # noqa: F401

pytestmark = pytest.mark.integration

REDIRECT = "https://claude.ai/api/mcp/auth_callback"


@pytest.fixture
def alice(app: FastAPI) -> Iterator[UserClient]:  # noqa: F811
    yield from _user(app, "alice")


@pytest.fixture
def bob(app: FastAPI) -> Iterator[UserClient]:  # noqa: F811
    yield from _user(app, "bob")


@pytest.fixture
def agent(app: FastAPI) -> Iterator[TestClient]:  # noqa: F811
    """The connecting app: no cookies, no Origin, only what it gets through OAuth."""
    with TestClient(app) as client:
        yield client


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _register(agent: TestClient, name: str = "Claude") -> str:
    response = agent.post(
        "/oauth/register", json={"client_name": name, "redirect_uris": [REDIRECT]}
    )
    assert response.status_code == 201, response.text
    assert response.json()["token_endpoint_auth_method"] == "none"
    client_id: str = response.json()["client_id"]
    return client_id


def _params(client_id: str, challenge: str, **extra: str) -> dict[str, str]:
    return {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "xyz",
        "scope": "study",
        "resource": f"{ORIGIN}/mcp",
        **extra,
    }


def _approve(person: UserClient, params: dict[str, str]) -> str:
    response = person.post("/api/v1/oauth/authorization/approve", json={"params": params})
    assert response.status_code == 200, response.text
    target = urlsplit(response.json()["redirect_to"])
    assert f"{target.scheme}://{target.netloc}{target.path}" == REDIRECT
    query = parse_qs(target.query)
    assert query["state"] == ["xyz"]
    assert query["iss"] == [ORIGIN]
    code: str = query["code"][0]
    return code


def _tokens(agent: TestClient, client_id: str, code: str, verifier: str) -> dict[str, Any]:
    response = agent.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "redirect_uri": REDIRECT,
            "code_verifier": verifier,
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    data: dict[str, Any] = response.json()
    return data


def _connect(agent: TestClient, person: UserClient) -> tuple[str, dict[str, Any]]:
    client_id = _register(agent)
    verifier, challenge = _pkce()
    code = _approve(person, _params(client_id, challenge))
    return client_id, _tokens(agent, client_id, code, verifier)


def _rpc(agent: TestClient, token: str, method: str, params: dict[str, Any] | None = None) -> Any:
    response = agent.post(
        "/mcp",
        headers={"Authorization": f"Bearer {token}"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert "error" not in body, body
    return body["result"]


def _call(agent: TestClient, token: str, tool: str, **arguments: Any) -> dict[str, Any]:
    result = _rpc(agent, token, "tools/call", {"name": tool, "arguments": arguments})
    assert result["isError"] is False, result
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    data: dict[str, Any] = result["structuredContent"]
    return data


def test_discovery_and_401_point_apps_to_sign_in(agent: TestClient) -> None:
    unauthorized = agent.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert unauthorized.status_code == 401
    challenge = unauthorized.headers["www-authenticate"]
    assert "/.well-known/oauth-protected-resource/mcp" in challenge

    resource = agent.get("/.well-known/oauth-protected-resource/mcp").json()
    assert resource["resource"] == f"{ORIGIN}/mcp"
    assert resource["authorization_servers"] == [ORIGIN]

    server = agent.get("/.well-known/oauth-authorization-server").json()
    assert server["issuer"] == ORIGIN
    assert server["code_challenge_methods_supported"] == ["S256"]
    assert server["registration_endpoint"] == f"{ORIGIN}/oauth/register"

    authorize = agent.get(
        "/oauth/authorize", params={"client_id": "abc", "state": "s"}, follow_redirects=False
    )
    assert authorize.status_code == 302
    assert authorize.headers["location"].startswith("/connect.html?")

    assert agent.get("/mcp").status_code == 405
    assert agent.post("/mcp", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_registration_refuses_unsafe_redirects(agent: TestClient) -> None:
    for uri in ("http://evil.example/cb", "javascript:alert(1)", "https://x.example/#frag"):
        response = agent.post("/oauth/register", json={"redirect_uris": [uri]})
        assert response.status_code == 400, uri
        assert response.json()["error"] == "invalid_redirect_uri"
    for uri in ("http://127.0.0.1:33418/callback", "cursor://anysphere.cursor/oauth"):
        assert agent.post("/oauth/register", json={"redirect_uris": [uri]}).status_code == 201


def test_connect_use_tools_refresh_and_disconnect(
    agent: TestClient, alice: UserClient, bob: UserClient
) -> None:
    client_id = _register(agent, "Claude")
    verifier, challenge = _pkce()
    params = _params(client_id, challenge)

    shown = alice.post("/api/v1/oauth/authorization", json={"params": params})
    assert shown.status_code == 200, shown.text
    assert shown.json() == {"client_name": "Claude", "redirect_host": "claude.ai"}

    # A wrong redirect address is refused, never followed.
    bad = alice.post(
        "/api/v1/oauth/authorization",
        json={"params": {**params, "redirect_uri": "https://evil.example/cb"}},
    )
    assert bad.status_code == 400

    code = _approve(alice, params)
    # The code needs the matching verifier, and works only once.
    wrong = agent.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "redirect_uri": REDIRECT,
            "code_verifier": _pkce()[0],
        },
    )
    assert wrong.status_code == 400
    assert wrong.json()["error"] == "invalid_grant"
    code = _approve(alice, params)
    tokens = _tokens(agent, client_id, code, verifier)
    again = agent.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "redirect_uri": REDIRECT,
            "code_verifier": verifier,
        },
    )
    assert again.status_code == 400
    access = tokens["access_token"]

    init = _rpc(agent, access, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})
    assert init["protocolVersion"] == "2025-06-18"
    assert init["capabilities"]["tools"] == {"listChanged": False}
    note = agent.post(
        "/mcp",
        headers={"Authorization": f"Bearer {access}"},
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
    )
    assert note.status_code == 202

    names = {tool["name"] for tool in _rpc(agent, access, "tools/list")["tools"]}
    assert {"search_materials", "create_note", "create_flashcard_deck", "get_note"} <= names

    subject = alice.post("/api/v1/subjects", json={"name": "Biology"})
    assert subject.status_code == 201, subject.text
    subject_id = subject.json()["id"]
    bob_subject = bob.post("/api/v1/subjects", json={"name": "Bob's secret"}).json()["id"]

    listed = _call(agent, access, "list_subjects")["subjects"]
    assert [item["name"] for item in listed] == ["Biology"]

    saved = _call(
        agent,
        access,
        "create_note",
        subject_id=subject_id,
        title="Cells",
        content="# Cells\n$E=mc^2$",
    )
    read = _call(agent, access, "get_note", note_id=saved["id"])
    assert read["content"].startswith("# Cells")
    assert alice.get(f"/api/v1/notes/{saved['id']}").status_code == 200

    deck = _call(
        agent,
        access,
        "create_flashcard_deck",
        subject_id=subject_id,
        title="Organelles",
        cards=[
            {"front": "Mitochondria", "back": "Makes ATP"},
            {"front": "Ribosome", "back": "Makes proteins"},
        ],
    )
    assert deck["cards"] == 2
    cards = _call(agent, access, "get_flashcard_deck", deck_id=deck["id"])["cards"]
    assert sorted(card["front"] for card in cards) == ["Mitochondria", "Ribosome"]

    assert _call(agent, access, "search_materials", query="cells")["results"] == []
    assert "streak_days" in _call(agent, access, "get_study_progress")

    # Someone else's subject is out of reach, and bad input is explained to the model.
    refused = _rpc(
        agent,
        access,
        "tools/call",
        {
            "name": "create_note",
            "arguments": {"subject_id": bob_subject, "title": "x", "content": "y"},
        },
    )
    assert refused["isError"] is True
    unknown = _rpc(agent, access, "tools/call", {"name": "list_notes", "arguments": {"limit": 0}})
    assert unknown["isError"] is True

    # Refresh tokens rotate: the old one stops working.
    refreshed = agent.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": tokens["refresh_token"],
        },
    )
    assert refreshed.status_code == 200, refreshed.text
    replay = agent.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": tokens["refresh_token"],
        },
    )
    assert replay.status_code == 400
    new_access = refreshed.json()["access_token"]
    assert _rpc(agent, new_access, "ping") == {}

    # Settings lists the app; disconnecting cuts it off at once.
    connections = alice.get("/api/v1/oauth/connections").json()
    assert connections["mcp_url"] == f"{ORIGIN}/mcp"
    assert [item["client_name"] for item in connections["items"]] == ["Claude"]
    grant_id = connections["items"][0]["id"]
    assert bob.delete(f"/api/v1/oauth/connections/{grant_id}").status_code == 404
    assert alice.delete(f"/api/v1/oauth/connections/{grant_id}").status_code == 204
    gone = agent.post(
        "/mcp",
        headers={"Authorization": f"Bearer {new_access}"},
        json={"jsonrpc": "2.0", "id": 2, "method": "ping"},
    )
    assert gone.status_code == 401


def test_cancel_sends_access_denied(agent: TestClient, alice: UserClient) -> None:
    client_id = _register(agent)
    _verifier, challenge = _pkce()
    response = alice.post(
        "/api/v1/oauth/authorization/deny", json={"params": _params(client_id, challenge)}
    )
    assert response.status_code == 200
    query = parse_qs(urlsplit(response.json()["redirect_to"]).query)
    assert query["error"] == ["access_denied"]
    assert query["state"] == ["xyz"]
    assert alice.get("/api/v1/oauth/connections").json()["items"] == []

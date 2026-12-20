"""Executable pytest-bdd scenarios for US-0003 (TASK-0007)."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from alembic import command
from authn.keyring import Ed25519Keyring
from composition.app import create_app
from core.config import Settings

scenarios("google_social.feature")


def _run_migrations(database_url: str) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


def _transport(claims: dict[str, Any]) -> httpx.MockTransport:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(200, json={"id_token": "bdd-id-tok", "access_token": "ga"})
        if request.url.path == "/tokeninfo":
            return httpx.Response(200, json=claims)
        return httpx.Response(404)

    return httpx.MockTransport(_handler)


@pytest.fixture
def bdd_google_ctx(tmp_path: Path) -> Iterator[dict[str, Any]]:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'bdd_google.db'}"
    _run_migrations(db_url)
    g_cid = "google-bdd-client"
    claims = {
        "aud": g_cid,
        "sub": "g-bdd-sub",
        "email": "elena.bdd@example.com",
        "email_verified": True,
    }
    settings = Settings(
        database_url=db_url,
        admin_api_key=secrets.token_urlsafe(16),
        issuer="https://auth.example.test",
        google_client_id=g_cid,
        google_client_secret=secrets.token_urlsafe(16),
        google_redirect_uri="https://auth.example.test/v1/auth/google/callback",
    )
    app = create_app(
        settings=settings,
        keyring=Ed25519Keyring.generate(issuer=settings.issuer),
        google_http_transport=_transport(claims),
    )
    with TestClient(app) as client:
        yield {"client": client, "app": app}


@given("a valid Postgres-persisted Google OAuth login state")
def given_login_state(bdd_google_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_google_ctx["client"]
    resp = client.get("/v1/auth/google/login", params={"redirect_uri": "/account"})
    assert resp.status_code == 200
    bdd_google_ctx["state"] = parse_qs(urlparse(resp.json()["authorization_url"]).query)["state"][0]


@when("Google redirects to the callback with a valid code and verified email")
def when_google_callback(bdd_google_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_google_ctx["client"]
    bdd_google_ctx["cb"] = client.get(
        "/v1/auth/google/callback",
        params={"code": "g-code", "state": bdd_google_ctx["state"]},
        follow_redirects=False,
    )


@then("the response sets portal_session and csrf_token cookies and emits zero tokens in the redirect URL")
def then_cookies_and_clean_url(bdd_google_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_google_ctx["client"]
    cb = bdd_google_ctx["cb"]
    assert cb.status_code == 302
    assert cb.headers["location"] == "/account"
    assert "token" not in cb.headers["location"]
    assert "portal_session" in client.cookies
    assert "csrf_token" in client.cookies


@given("authenticated user Elena starts Google account linking")
def given_elena_starts_link(bdd_google_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_google_ctx["client"]
    pw = f"Elena-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": "elena@example.com", "password": pw}).status_code == 201
    assert client.post("/v1/users", json={"email": "other@example.com", "password": pw}).status_code == 201
    assert client.post("/v1/auth/login", json={"email": "elena@example.com", "password": pw}).status_code == 200
    link_resp = client.get("/v1/auth/google/link", params={"redirect_uri": "/account"})
    bdd_google_ctx["link_state"] = parse_qs(urlparse(link_resp.json()["authorization_url"]).query)["state"][0]
    bdd_google_ctx["pw"] = pw


@when("a different browser session submits the callback with Elena's link state")
def when_different_browser_submits(bdd_google_ctx: dict[str, Any]) -> None:
    other = TestClient(bdd_google_ctx["app"])
    with other:
        assert other.post("/v1/auth/login", json={"email": "other@example.com", "password": bdd_google_ctx["pw"]}).status_code == 200
        bdd_google_ctx["hijack_cb"] = other.get(
            "/v1/auth/google/callback",
            params={"code": "g-code", "state": bdd_google_ctx["link_state"]},
            follow_redirects=False,
        )
        bdd_google_ctx["other_identities"] = other.get("/v1/users/me").json()["linked_identities"]


@then("the callback redirects with session_mismatch and performs zero identity mutations")
def then_session_mismatch(bdd_google_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_google_ctx["client"]
    assert bdd_google_ctx["hijack_cb"].status_code == 302
    assert "error=session_mismatch" in bdd_google_ctx["hijack_cb"].headers["location"]
    assert bdd_google_ctx["other_identities"] == []
    assert client.get("/v1/users/me").json()["linked_identities"] == []


@given("a Google-only user with has_password false")
def given_google_only_user(bdd_google_ctx: dict[str, Any]) -> None:
    given_login_state(bdd_google_ctx)
    when_google_callback(bdd_google_ctx)


@when("the user calls DELETE on the Google identity with X-CSRF-Token")
def when_delete_google_identity(bdd_google_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_google_ctx["client"]
    csrf = client.cookies["csrf_token"]
    bdd_google_ctx["blocked_resp"] = client.delete(
        "/v1/users/me/identities/google",
        headers={"X-CSRF-Token": csrf},
    )
    bdd_google_ctx["csrf"] = csrf


@then("the server rejects the unlink with 409 Conflict until a password is set")
def then_409_until_password(bdd_google_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_google_ctx["client"]
    assert bdd_google_ctx["blocked_resp"].status_code == 409
    assert (
        client.post(
            "/v1/users/me/password",
            headers={"X-CSRF-Token": bdd_google_ctx["csrf"]},
            json={"new_password": f"Unlock-{secrets.token_hex(6)}!"},
        ).status_code
        == 200
    )
    assert (
        client.delete(
            "/v1/users/me/identities/google",
            headers={"X-CSRF-Token": bdd_google_ctx["csrf"]},
        ).status_code
        == 204
    )

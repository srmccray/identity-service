"""Frontdoor tests for ALLOW_PASSWORD_AUTH and ALLOWED_EMAILS access controls."""

from __future__ import annotations

import secrets
import sqlite3
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient

from alembic import command
from authn.keyring import Ed25519Keyring
from composition.app import create_app
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_migrations(database_url: str) -> None:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


def _make_google_transport(claims_by_code: dict[str, dict[str, Any]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            parsed = parse_qs(request.content.decode("utf-8"))
            code = parsed["code"][0]
            return httpx.Response(200, json={"id_token": f"tok-{code}", "access_token": "ga"})
        if request.url.path == "/tokeninfo":
            id_tok = request.url.params["id_token"]
            code = id_tok.removeprefix("tok-")
            return httpx.Response(200, json=claims_by_code[code])
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.fixture
def locked_env(tmp_path: Path) -> Iterator[tuple[TestClient, Path, Ed25519Keyring]]:
    db_file = tmp_path / "access_policy.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    _run_migrations(db_url)

    g_client_id = "google-locked-client"
    claims_map = {
        "code-owner": {
            "aud": g_client_id,
            "sub": "g-owner-1",
            "email": "OWNER@example.com",
            "email_verified": True,
        },
        "code-intruder": {
            "aud": g_client_id,
            "sub": "g-other-1",
            "email": "other@example.com",
            "email_verified": True,
        },
    }
    prefix = "/identity-service/prod"
    settings = Settings(
        _env_file=None,
        app_env="production",
        database_url=db_url,
        ssm_parameter_prefix=prefix,
        ssm_loader=lambda _p: {
            f"{prefix}/ALLOW_PASSWORD_AUTH": "false",
            f"{prefix}/ALLOWED_EMAILS": "  Owner@Example.com , second@example.com ",
        },
        google_client_id=g_client_id,
        google_client_secret=secrets.token_urlsafe(16),
        google_redirect_uri="https://auth.example.test/v1/auth/google/callback",
    )
    keyring = Ed25519Keyring.generate(issuer="https://auth.example.test")
    app = create_app(
        settings=settings,
        keyring=keyring,
        google_http_transport=_make_google_transport(claims_map),
    )
    with TestClient(app) as client:
        yield client, db_file, keyring


def test_password_flows_blocked_and_config_reflects_google_only(
    locked_env: tuple[TestClient, Path, Ed25519Keyring],
) -> None:
    client, _db_file, keyring = locked_env
    cfg = client.get("/v1/auth/config")
    assert cfg.status_code == 200
    assert cfg.json() == {"password_auth_enabled": False, "google_auth_enabled": True}

    pw = f"Secret-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": "owner@example.com", "password": pw}).status_code == 403
    assert client.post("/v1/auth/login", json={"email": "owner@example.com", "password": pw}).status_code == 403
    assert (
        client.post(
            "/v1/auth/password-reset/request",
            json={"email": "owner@example.com"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/v1/auth/password-reset/confirm",
            json={"token": "tok-1", "new_password": pw},
        ).status_code
        == 403
    )

    bearer = keyring.mint_access_token(
        sub=str(uuid.uuid4()),
        aud="identity-service",
        email="owner@example.com",
    )
    assert (
        client.post(
            "/v1/users/me/password",
            headers={"Authorization": f"Bearer {bearer}"},
            json={"new_password": pw},
        ).status_code
        == 403
    )


def test_google_login_enforces_allowed_emails_allowlist(
    locked_env: tuple[TestClient, Path, Ed25519Keyring],
) -> None:
    client, db_file, _keyring = locked_env

    # Unauthorized email is rejected before user provisioning or cookie issuance.
    bad_init = client.get("/v1/auth/google/login", params={"redirect_uri": "/account"})
    assert bad_init.status_code == 200
    bad_state = parse_qs(urlparse(bad_init.json()["authorization_url"]).query)["state"][0]
    bad_cb = client.get(
        "/v1/auth/google/callback",
        params={"code": "code-intruder", "state": bad_state},
        follow_redirects=False,
    )
    assert bad_cb.status_code == 302
    assert bad_cb.headers["location"] == "/login?error=access_denied"
    assert "portal_session" not in bad_cb.cookies

    with sqlite3.connect(db_file) as conn:
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        denied_count = conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE event_type = ?",
            ("auth.google_login_denied",),
        ).fetchone()[0]
    assert user_count == 0
    assert denied_count == 1

    # Allowed email (matched case-insensitively) signs in cleanly and sets cookies.
    ok_init = client.get("/v1/auth/google/login", params={"redirect_uri": "/account"})
    ok_state = parse_qs(urlparse(ok_init.json()["authorization_url"]).query)["state"][0]
    ok_cb = client.get(
        "/v1/auth/google/callback",
        params={"code": "code-owner", "state": ok_state},
        follow_redirects=False,
    )
    assert ok_cb.status_code == 302
    assert ok_cb.headers["location"] == "/account"
    assert "portal_session" in client.cookies
    assert "csrf_token" in client.cookies

"""Executable pytest-bdd scenarios for ALLOW_PASSWORD_AUTH and ALLOWED_EMAILS (TASK-0026)."""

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

REPO_ROOT = Path(__file__).resolve().parent.parent
scenarios("access_policy.feature")


def _make_google_transport(claims_by_code: dict[str, dict[str, Any]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            code = parse_qs(request.content.decode("utf-8"))["code"][0]
            return httpx.Response(200, json={"id_token": f"tok-{code}", "access_token": "ga"})
        if request.url.path == "/tokeninfo":
            code = request.url.params["id_token"].removeprefix("tok-")
            return httpx.Response(200, json=claims_by_code[code])
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.fixture
def access_ctx(tmp_path: Path) -> Iterator[dict[str, Any]]:
    db_file = tmp_path / "bdd_access.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    g_client_id = "google-bdd-client"
    claims_map = {
        "allowed": {
            "aud": g_client_id,
            "sub": "g-allow-1",
            "email": "OWNER@example.com",
            "email_verified": True,
        },
        "blocked": {
            "aud": g_client_id,
            "sub": "g-block-1",
            "email": "stranger@example.com",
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
            f"{prefix}/ALLOWED_EMAILS": "owner@example.com",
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
        yield {"client": client}


@given("an identity service configured with ALLOW_PASSWORD_AUTH=false and ALLOWED_EMAILS")
def given_locked_service(access_ctx: dict[str, Any]) -> None:
    assert access_ctx["client"] is not None


@when('a client checks GET "/v1/auth/config" and attempts password registration and login')
def when_check_password_endpoints(access_ctx: dict[str, Any]) -> None:
    client: TestClient = access_ctx["client"]
    pw = f"Secret-{secrets.token_hex(6)}!"
    access_ctx["cfg"] = client.get("/v1/auth/config")
    access_ctx["register"] = client.post("/v1/users", json={"email": "owner@example.com", "password": pw})
    access_ctx["login"] = client.post("/v1/auth/login", json={"email": "owner@example.com", "password": pw})


@then("auth config reports password_auth_enabled false and google_auth_enabled true")
def then_config_google_only(access_ctx: dict[str, Any]) -> None:
    assert access_ctx["cfg"].status_code == 200
    assert access_ctx["cfg"].json() == {"password_auth_enabled": False, "google_auth_enabled": True}


@then("password registration and login endpoints return HTTP 403")
def then_password_blocked(access_ctx: dict[str, Any]) -> None:
    assert access_ctx["register"].status_code == 403
    assert access_ctx["login"].status_code == 403


@when("an unlisted email completes Google OAuth versus an allowlisted email")
def when_google_oauth_checked(access_ctx: dict[str, Any]) -> None:
    client: TestClient = access_ctx["client"]
    bad_init = client.get("/v1/auth/google/login", params={"redirect_uri": "/account"})
    bad_state = parse_qs(urlparse(bad_init.json()["authorization_url"]).query)["state"][0]
    access_ctx["bad_cb"] = client.get(
        "/v1/auth/google/callback",
        params={"code": "blocked", "state": bad_state},
        follow_redirects=False,
    )
    ok_init = client.get("/v1/auth/google/login", params={"redirect_uri": "/account"})
    ok_state = parse_qs(urlparse(ok_init.json()["authorization_url"]).query)["state"][0]
    access_ctx["ok_cb"] = client.get(
        "/v1/auth/google/callback",
        params={"code": "allowed", "state": ok_state},
        follow_redirects=False,
    )


@then('the unlisted email is redirected with error "access_denied" without a session cookie')
def then_unlisted_blocked(access_ctx: dict[str, Any]) -> None:
    bad_cb = access_ctx["bad_cb"]
    assert bad_cb.status_code == 302
    assert bad_cb.headers["location"] == "/login?error=access_denied"
    assert "portal_session" not in bad_cb.cookies


@then('the allowlisted email signs in and receives a "portal_session" cookie')
def then_allowlisted_signed_in(access_ctx: dict[str, Any]) -> None:
    assert access_ctx["ok_cb"].status_code == 302
    assert access_ctx["ok_cb"].headers["location"] == "/account"
    assert "portal_session" in access_ctx["client"].cookies

"""Executable pytest-bdd scenarios for US-0002 and US-0004 (TASK-0006)."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from authn.keyring import Ed25519Keyring
from authn.pkce import compute_s256_challenge
from core.app import create_app
from core.config import Settings

scenarios("oidc_sessions.feature")


def _run_migrations(database_url: str) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


@pytest.fixture
def bdd_ctx(tmp_path: Path) -> Iterator[dict[str, Any]]:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'bdd_oidc.db'}"
    _run_migrations(db_url)
    admin_key = secrets.token_urlsafe(24)
    settings = Settings(
        database_url=db_url,
        admin_api_key=admin_key,
        issuer="https://auth.example.test",
    )
    keyring = Ed25519Keyring.generate(issuer=settings.issuer)
    app = create_app(settings=settings, keyring=keyring)
    with TestClient(app) as client:
        yield {"client": client, "admin_key": admin_key}


def _ensure_client(
    ctx: dict[str, Any], client_id: str, display_name: str, redirect_uri: str
) -> None:
    client: TestClient = ctx["client"]
    resp = client.post(
        "/v1/admin/clients",
        headers={"X-Admin-Key": ctx["admin_key"]},
        json={
            "client_id": client_id,
            "display_name": display_name,
            "redirect_uris": [redirect_uri],
        },
    )
    assert resp.status_code == 201


def _register_and_login(ctx: dict[str, Any], email: str) -> None:
    client: TestClient = ctx["client"]
    pw = f"BddPass-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": email, "password": pw}).status_code == 201
    assert client.post("/v1/auth/login", json={"email": email, "password": pw}).status_code == 200


@given('a registered OIDC client "movie-ranking-web" and an authenticated user')
def given_client_and_user(bdd_ctx: dict[str, Any]) -> None:
    redirect_uri = "https://movies.example.test/auth/callback"
    _ensure_client(bdd_ctx, "movie-ranking-web", "Movie Ranking", redirect_uri)
    _register_and_login(bdd_ctx, "bdd.oidc@example.com")
    bdd_ctx["redirect_uri"] = redirect_uri


@when("an authorization code is issued for an S256 PKCE challenge")
def when_code_issued(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    verifier = secrets.token_urlsafe(48)
    challenge = compute_s256_challenge(verifier)
    resp = client.get(
        "/oauth/authorize",
        params={
            "client_id": "movie-ranking-web",
            "redirect_uri": bdd_ctx["redirect_uri"],
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "openid profile email offline_access",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    bdd_ctx["verifier"] = verifier
    bdd_ctx["challenge"] = challenge
    bdd_ctx["code"] = parse_qs(urlparse(resp.headers["location"]).query)["code"][0]


@then("exchanging the code with a mismatched code_verifier returns 400")
def then_bad_verifier_400(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    bad = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "movie-ranking-web",
            "code": bdd_ctx["code"],
            "redirect_uri": bdd_ctx["redirect_uri"],
            "code_verifier": secrets.token_urlsafe(48),
        },
    )
    assert bad.status_code == 400


@then("exchanging a fresh code with the matching code_verifier returns 200 with EdDSA tokens")
def then_good_verifier_200(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    fresh = client.get(
        "/oauth/authorize",
        params={
            "client_id": "movie-ranking-web",
            "redirect_uri": bdd_ctx["redirect_uri"],
            "response_type": "code",
            "code_challenge": bdd_ctx["challenge"],
            "code_challenge_method": "S256",
            "scope": "openid profile email offline_access",
        },
        follow_redirects=False,
    )
    fresh_code = parse_qs(urlparse(fresh.headers["location"]).query)["code"][0]
    ok = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "movie-ranking-web",
            "code": fresh_code,
            "redirect_uri": bdd_ctx["redirect_uri"],
            "code_verifier": bdd_ctx["verifier"],
        },
    )
    assert ok.status_code == 200
    assert "access_token" in ok.json()
    assert "id_token" in ok.json()
    assert "refresh_token" in ok.json()


@given("an active OIDC refresh token RT-1")
def given_active_rt1(bdd_ctx: dict[str, Any]) -> None:
    given_client_and_user(bdd_ctx)
    when_code_issued(bdd_ctx)
    client: TestClient = bdd_ctx["client"]
    tok = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "movie-ranking-web",
            "code": bdd_ctx["code"],
            "redirect_uri": bdd_ctx["redirect_uri"],
            "code_verifier": bdd_ctx["verifier"],
        },
    )
    assert tok.status_code == 200
    bdd_ctx["rt_1"] = tok.json()["refresh_token"]


@when("the client rotates RT-1 to RT-2 and an attacker replays RT-1")
def when_rotate_and_replay(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    rot = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": "movie-ranking-web",
            "refresh_token": bdd_ctx["rt_1"],
        },
    )
    assert rot.status_code == 200
    bdd_ctx["rt_2"] = rot.json()["refresh_token"]
    bdd_ctx["replay_resp"] = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": "movie-ranking-web",
            "refresh_token": bdd_ctx["rt_1"],
        },
    )


@then("replaying RT-1 returns 401 and subsequent use of RT-2 also returns 401")
def then_both_401(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    assert bdd_ctx["replay_resp"].status_code == 401
    rt2_resp = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": "movie-ranking-web",
            "refresh_token": bdd_ctx["rt_2"],
        },
    )
    assert rt2_resp.status_code == 401


@given('a user with an active httpOnly portal_session cookie and a second registered app "watchlist-app"')
def given_portal_and_second_app(bdd_ctx: dict[str, Any]) -> None:
    _ensure_client(bdd_ctx, "watchlist-app", "Watchlist App", "https://watchlist.example.test/cb")
    _register_and_login(bdd_ctx, "sso.bdd@example.com")


@when('\"watchlist-app\" calls authorize with prompt=none')
def when_silent_sso(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    challenge = compute_s256_challenge(secrets.token_urlsafe(48))
    bdd_ctx["sso_resp"] = client.get(
        "/oauth/authorize",
        params={
            "client_id": "watchlist-app",
            "redirect_uri": "https://watchlist.example.test/cb",
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "none",
        },
        follow_redirects=False,
    )


@then("authorize redirects with an authorization code without prompting")
def then_silent_code(bdd_ctx: dict[str, Any]) -> None:
    resp = bdd_ctx["sso_resp"]
    assert resp.status_code == 302
    assert "code=" in resp.headers["location"]


@then("unsafe session revocation without X-CSRF-Token returns 403 while matching X-CSRF-Token returns 200")
def then_csrf_enforced(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    assert client.post("/v1/users/me/sessions/revoke-others").status_code == 403
    csrf = client.cookies.get("csrf_token")
    assert csrf
    ok = client.post(
        "/v1/users/me/sessions/revoke-others",
        headers={"X-CSRF-Token": csrf},
    )
    assert ok.status_code == 200

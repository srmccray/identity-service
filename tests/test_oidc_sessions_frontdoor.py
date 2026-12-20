"""Blackbox frontdoor tests for OIDC PKCE, rotating refresh families, and portal cookies (TASK-0006)."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import bcrypt
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient

from alembic import command
from authn.keyring import Ed25519Keyring
from authn.pkce import compute_s256_challenge
from composition.app import create_app
from core.config import Settings


def _run_migrations(database_url: str) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


@pytest.fixture
def oidc_env(tmp_path: Path) -> Iterator[tuple[TestClient, str]]:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'oidc.db'}"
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
        yield client, admin_key


def _register_client(
    client: TestClient,
    admin_key: str,
    *,
    client_id: str,
    display_name: str,
    redirect_uri: str,
) -> None:
    resp = client.post(
        "/v1/admin/clients",
        headers={"X-Admin-Key": admin_key},
        json={
            "client_id": client_id,
            "display_name": display_name,
            "redirect_uris": [redirect_uri],
            "logo_url": "https://movies.example.test/logo.svg",
            "accent_color": "#a855f7",
        },
    )
    assert resp.status_code == 201


def test_oidc_pkce_flow_and_refresh_replay_family_revocation(
    oidc_env: tuple[TestClient, str],
) -> None:
    client, admin_key = oidc_env
    redirect_uri = "https://movies.example.test/auth/callback"
    client_id = "movie-ranking-web"
    _register_client(
        client,
        admin_key,
        client_id=client_id,
        display_name="Movie Ranking",
        redirect_uri=redirect_uri,
    )

    branding = client.get(f"/v1/oidc/clients/{client_id}")
    assert branding.status_code == 200
    assert branding.json()["display_name"] == "Movie Ranking"

    pw = f"Secret-{secrets.token_hex(6)}!"
    reg = client.post("/v1/users", json={"email": "elena@example.com", "password": pw})
    assert reg.status_code == 201
    user_id = reg.json()["id"]

    verifier = secrets.token_urlsafe(48)
    challenge = compute_s256_challenge(verifier)

    unauth_authz = client.get(
        "/oauth/authorize",
        params={
            "client_id": "movie-ranking-web",
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid profile email offline_access",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "st-1",
        },
        follow_redirects=False,
    )
    assert unauth_authz.status_code == 302
    assert unauth_authz.headers["location"].startswith("/login?")

    login_resp = client.post("/v1/auth/login", json={"email": "elena@example.com", "password": pw})
    assert login_resp.status_code == 200
    assert "portal_session" in client.cookies
    assert "csrf_token" in client.cookies

    bad_authz = client.get(
        "/oauth/authorize",
        params={
            "client_id": "movie-ranking-web",
            "redirect_uri": "https://evil.example.test/cb",
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
        follow_redirects=False,
    )
    assert bad_authz.status_code == 400

    authz = client.get(
        "/oauth/authorize",
        params={
            "client_id": "movie-ranking-web",
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid profile email offline_access",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "st-2",
            "nonce": "nonce-abc",
        },
        follow_redirects=False,
    )
    assert authz.status_code == 302
    loc = urlparse(authz.headers["location"])
    qs = parse_qs(loc.query)
    assert qs["state"] == ["st-2"]
    code_1 = qs["code"][0]

    bad_pkce = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "movie-ranking-web",
            "code": code_1,
            "redirect_uri": redirect_uri,
            "code_verifier": secrets.token_urlsafe(48),
        },
    )
    assert bad_pkce.status_code == 400

    ok_token = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "movie-ranking-web",
            "code": code_1,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        },
    )
    assert ok_token.status_code == 200
    tok_json = ok_token.json()
    assert tok_json["token_type"] == "Bearer"
    assert "id_token" in tok_json
    rt_1 = tok_json["refresh_token"]

    userinfo = client.get(
        "/oauth/userinfo",
        headers={"Authorization": f"Bearer {tok_json['access_token']}"},
    )
    assert userinfo.status_code == 200
    assert userinfo.json()["sub"] == user_id

    rotated = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": "movie-ranking-web",
            "refresh_token": rt_1,
        },
    )
    assert rotated.status_code == 200
    rt_2 = rotated.json()["refresh_token"]
    assert rt_2 != rt_1

    replay = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": "movie-ranking-web",
            "refresh_token": rt_1,
        },
    )
    assert replay.status_code == 401

    descendant_rejected = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": "movie-ranking-web",
            "refresh_token": rt_2,
        },
    )
    assert descendant_rejected.status_code == 401


def test_silent_sso_csrf_enforcement_and_v1_bcrypt_login(
    oidc_env: tuple[TestClient, str],
) -> None:
    client, admin_key = oidc_env
    _register_client(
        client,
        admin_key,
        client_id="watchlist-app",
        display_name="Watchlist App",
        redirect_uri="https://watchlist.example.test/cb",
    )

    legacy_pw = f"Legacy-{secrets.token_hex(6)}!"
    legacy_hash = bcrypt.hashpw(legacy_pw.encode("utf-8"), bcrypt.gensalt(rounds=4)).decode("utf-8")
    v1_id = "11111111-2222-3333-4444-555555555555"
    imp = client.post(
        "/v1/admin/migrations/users",
        headers={"X-Admin-Key": admin_key},
        json={
            "users": [
                {
                    "id": v1_id,
                    "email": "v1.login@example.com",
                    "hashed_password": legacy_hash,
                    "email_verified": True,
                }
            ]
        },
    )
    assert imp.status_code == 200

    verifier = secrets.token_urlsafe(48)
    challenge = compute_s256_challenge(verifier)
    no_session = client.get(
        "/oauth/authorize",
        params={
            "client_id": "watchlist-app",
            "redirect_uri": "https://watchlist.example.test/cb",
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "none",
            "state": "s-none",
        },
        follow_redirects=False,
    )
    assert no_session.status_code == 302
    assert "error=login_required" in no_session.headers["location"]

    login_form = client.post(
        "/v1/auth/login",
        data={"username": "v1.login@example.com", "password": legacy_pw},
    )
    assert login_form.status_code == 200
    assert login_form.json()["user"]["id"] == v1_id

    silent = client.get(
        "/oauth/authorize",
        params={
            "client_id": "watchlist-app",
            "redirect_uri": "https://watchlist.example.test/cb",
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "none",
            "state": "s-ok",
        },
        follow_redirects=False,
    )
    assert silent.status_code == 302
    assert "code=" in silent.headers["location"]

    sessions_list = client.get("/v1/users/me/sessions")
    assert sessions_list.status_code == 200
    assert len(sessions_list.json()["items"]) >= 2

    no_csrf = client.post("/v1/users/me/sessions/revoke-others")
    assert no_csrf.status_code == 403

    csrf_token = client.cookies.get("csrf_token")
    assert csrf_token
    with_csrf = client.post(
        "/v1/users/me/sessions/revoke-others",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert with_csrf.status_code == 200
    assert with_csrf.json()["revoked_count"] >= 1

    logout_resp = client.post("/v1/auth/logout")
    assert logout_resp.status_code == 204
    after_logout = client.get("/v1/users/me")
    assert after_logout.status_code == 401

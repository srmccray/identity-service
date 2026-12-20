"""Blackbox frontdoor tests for Hosted Auth & Account Portal and OIDC flow (TASK-0008)."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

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
def portal_env(tmp_path: Path) -> Iterator[tuple[TestClient, str]]:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'portal.db'}"
    _run_migrations(db_url)
    admin_key = secrets.token_urlsafe(24)
    settings = Settings(
        database_url=db_url,
        admin_api_key=admin_key,
        issuer="https://auth.example.test",
    )
    app = create_app(
        settings=settings,
        keyring=Ed25519Keyring.generate(issuer=settings.issuer),
        portal_dir=Path(__file__).resolve().parent.parent / "portal",
    )
    with TestClient(app) as client:
        yield client, admin_key


def test_portal_serves_spa_assets_and_drives_oidc_pkce_flow(
    portal_env: tuple[TestClient, str],
) -> None:
    client, admin_key = portal_env
    client_id = "movie-ranking-web"
    callback_uri = "https://movies.example.test/auth/callback"
    assert (
        client.post(
            "/v1/admin/clients",
            headers={"X-Admin-Key": admin_key},
            json={
                "client_id": client_id,
                "display_name": "Movie Ranking",
                "redirect_uris": [callback_uri],
                "accent_color": "#a855f7",
            },
        ).status_code
        == 201
    )

    for route in ("/login", "/register", "/forgot-password", "/reset-password", "/account"):
        page = client.get(route)
        assert page.status_code == 200
        assert "text/html" in page.headers["content-type"]
        assert "/assets/app.js" in page.text

    js = client.get("/assets/app.js")
    assert js.status_code == 200
    assert "localStorage" not in js.text
    assert client.get("/assets/../pyproject.toml").status_code == 404

    verifier = secrets.token_urlsafe(48)
    challenge = compute_s256_challenge(verifier)
    oidc_params = {
        "client_id": client_id,
        "redirect_uri": callback_uri,
        "response_type": "code",
        "scope": "openid profile email offline_access",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "portal-st-1",
    }
    authz_redirect = client.get("/oauth/authorize", params=oidc_params, follow_redirects=False)
    assert authz_redirect.status_code == 302
    assert authz_redirect.headers["location"].startswith("/login?")

    branding = client.get(f"/v1/oidc/clients/{client_id}")
    assert branding.status_code == 200
    assert branding.json()["display_name"] == "Movie Ranking"

    pw = f"PortalPass-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": "portal.user@example.com", "password": pw}).status_code == 201
    assert client.post("/v1/auth/login", json={"email": "portal.user@example.com", "password": pw}).status_code == 200

    resumed = client.get("/oauth/authorize", params=oidc_params, follow_redirects=False)
    assert resumed.status_code == 302
    code = parse_qs(urlparse(resumed.headers["location"]).query)["code"][0]
    tok = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "redirect_uri": callback_uri,
            "code_verifier": verifier,
        },
    )
    assert tok.status_code == 200

    csrf = client.cookies["csrf_token"]
    assert client.post("/v1/users/me/sessions/revoke-others").status_code == 403
    assert (
        client.post(
            "/v1/users/me/sessions/revoke-others",
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )

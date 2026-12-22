"""Blackbox frontdoor tests for per-client allowed_auth_methods and OIDC idp_hint=google."""

from __future__ import annotations

import asyncio
import base64
import hashlib
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from composition.app import create_app
from core.config import Settings
from core.database import Base


def _make_client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "auth_methods.db"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        admin_api_key="test-admin-key",
        issuer="https://auth.example.test",
    )
    app = create_app(settings=settings, mount_portal=False)

    async def _init() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    return TestClient(app)


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def test_google_only_client_enforces_allowed_methods_and_idp_hint(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    admin_hdr = {"X-Admin-Key": "test-admin-key"}
    reg = client.post(
        "/v1/admin/clients",
        headers=admin_hdr,
        json={
            "client_id": "movie-ranking-only-google",
            "display_name": "Movie Ranking",
            "redirect_uris": ["https://movies.example.test/api/v1/auth/callback"],
            "allowed_auth_methods": ["google"],
            "logo_url": "https://movies.example.test/logo-mark.png",
        },
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["allowed_auth_methods"] == ["google"]

    branding = client.get("/v1/oidc/clients/movie-ranking-only-google")
    assert branding.status_code == 200
    assert branding.json()["allowed_auth_methods"] == ["google"]
    assert branding.json()["logo_url"] == "https://movies.example.test/logo-mark.png"

    # Register user and verify password login is rejected when targeting google-only client
    client.post("/v1/users", json={"email": "sam@example.com", "password": "StrongPassword123!"})
    denied_pw = client.post(
        "/v1/auth/login",
        json={
            "email": "sam@example.com",
            "password": "StrongPassword123!",
            "client_id": "movie-ranking-only-google",
        },
    )
    assert denied_pw.status_code == 400

    # Password portal session must NOT satisfy Silent SSO for google-only client
    pw_ok = client.post(
        "/v1/auth/login",
        json={"email": "sam@example.com", "password": "StrongPassword123!"},
    )
    assert pw_ok.status_code == 200

    verifier = "verifier_" + ("x" * 40)
    auth_resp = client.get(
        "/oauth/authorize",
        params={
            "client_id": "movie-ranking-only-google",
            "redirect_uri": "https://movies.example.test/api/v1/auth/callback",
            "response_type": "code",
            "code_challenge": _s256(verifier),
            "code_challenge_method": "S256",
            "scope": "openid profile email",
            "state": "st_1",
            "idp_hint": "google",
        },
        follow_redirects=False,
    )
    assert auth_resp.status_code == 302
    loc = auth_resp.headers["location"]
    parsed = urlparse(loc)
    # Without Google credentials configured in unit test app, falls back to /login preserving idp_hint=google;
    # with Google configured, redirects straight to Google OAuth (never minting a password-backed code!).
    assert parsed.path == "/login"
    qs = parse_qs(parsed.query)
    assert qs.get("idp_hint") == ["google"]

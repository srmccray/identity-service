"""Blackbox FastAPI tests for identity_client.bff router and dependencies."""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from identity_client import (
    BFFConfig,
    Principal,
    SiteKeyRing,
    build_bff_router,
    create_bff_principal_dependency,
    verify_site_token,
)
from identity_client.testing import LocalIssuer


def _make_bff_app(
    issuer: LocalIssuer,
    *,
    owner_emails: frozenset[str] | None = None,
    site_ring: SiteKeyRing | None = None,
) -> tuple[FastAPI, BFFConfig]:
    cfg = BFFConfig(
        issuer=issuer.issuer,
        client_id=issuer.audience,
        public_base_url="https://app.example.test",
        state_signing_key="bff-state-signing-key",
        cookie_prefix="app",
        cookie_secure=False,
        idp_hint="google",
        owner_emails=owner_emails,
        site_cookie_name="app_site" if site_ring is not None else None,
    )
    verifier = issuer.verifier()
    principal_dep = create_bff_principal_dependency(cfg, verifier)
    app = FastAPI()
    app.include_router(
        build_bff_router(
            cfg,
            verifier,
            principal_dep=principal_dep,
            site_key_ring=(lambda: site_ring) if site_ring is not None else None,
            transport=issuer.mock_transport(),
        )
    )

    @app.post("/api/v1/items")
    async def write_item(principal: Principal = Depends(principal_dep)) -> dict[str, str]:
        return {"owner": principal.sub}

    return app, cfg


def _complete_login(client: TestClient, issuer: LocalIssuer, cfg: BFFConfig, *, email: str) -> None:
    login_resp = client.get("/api/v1/auth/login?return_to=/dashboard", follow_redirects=False)
    assert login_resp.status_code == 302
    loc = urlparse(login_resp.headers["location"])
    qs = parse_qs(loc.query)
    assert qs["idp_hint"] == ["google"]
    code = issuer.issue_authorization_code(
        client_id=cfg.client_id,
        redirect_uri=cfg.callback_uri,
        code_challenge=qs["code_challenge"][0],
        sub="usr-1",
        email=email,
    )
    cb_resp = client.get(
        "/api/v1/auth/callback",
        params={"code": code, "state": qs["state"][0]},
        follow_redirects=False,
    )
    assert cb_resp.status_code == 302
    assert cb_resp.headers["location"] == "/dashboard"


def test_bff_full_lifecycle_csrf_refresh_resume_and_site_cookie() -> None:
    issuer = LocalIssuer(issuer="https://auth.example.test", audience="my-app-web")
    ring = SiteKeyRing.generate(datetime(2026, 12, 25, 12, 0, tzinfo=UTC))
    app, cfg = _make_bff_app(issuer, owner_emails=frozenset({"owner@example.test"}), site_ring=ring)
    client = TestClient(app)

    _complete_login(client, issuer, cfg, email="owner@example.test")

    # Edge site cookie is minted and verifies against SiteKeyRing
    site_cookie = client.cookies.get("app_site")
    assert site_cookie is not None
    assert verify_site_token(site_cookie, ring, now_ts=int(datetime.now(UTC).timestamp())) is True

    # /me succeeds via HttpOnly access cookie
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "owner@example.test"

    # Unsafe POST requires CSRF double-submit header
    assert client.post("/api/v1/items").status_code == 403
    csrf = client.cookies.get("csrf_token")
    assert csrf
    assert client.post("/api/v1/items", headers={"X-CSRF-Token": csrf}).status_code == 200

    # Refresh rotates tokens and requires CSRF
    assert client.post("/api/v1/auth/refresh").status_code == 403
    old_refresh = client.cookies.get("app_refresh_token")
    assert client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}).status_code == 204
    new_refresh = client.cookies.get("app_refresh_token")
    assert new_refresh and new_refresh != old_refresh

    # /resume silently refreshes and redirects back to sanitized return_to
    resumed = client.get("/api/v1/auth/resume?return_to=/settings", follow_redirects=False)
    assert resumed.status_code == 302
    assert resumed.headers["location"] == "/settings"

    # Replaying an already-consumed refresh token fails and clears session cookies
    client.cookies.set("app_refresh_token", old_refresh or "")
    csrf_after = client.cookies.get("csrf_token") or ""
    replay = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_after})
    assert replay.status_code == 401
    assert replay.headers.get("content-type", "").startswith("application/problem+json")

    # /resume without a valid refresh token redirects to /login and clears cookies
    unauth_resume = client.get("/api/v1/auth/resume?return_to=https://evil.test", follow_redirects=False)
    assert unauth_resume.status_code == 302
    assert unauth_resume.headers["location"] == "/api/v1/auth/login?return_to=%2F"

    # Logout clears cookies
    _complete_login(client, issuer, cfg, email="owner@example.test")
    csrf_logout = client.cookies.get("csrf_token") or ""
    assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_logout}).status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_bff_owner_allowlist_rejects_non_owner_and_clears_cookies() -> None:
    issuer = LocalIssuer(issuer="https://auth.example.test", audience="my-app-web")
    app, cfg = _make_bff_app(issuer, owner_emails=frozenset({"owner@example.test"}))
    client = TestClient(app)

    login_resp = client.get("/api/v1/auth/login", follow_redirects=False)
    qs = parse_qs(urlparse(login_resp.headers["location"]).query)
    code = issuer.issue_authorization_code(
        client_id=cfg.client_id,
        redirect_uri=cfg.callback_uri,
        code_challenge=qs["code_challenge"][0],
        sub="usr-stranger",
        email="stranger@example.test",
    )
    cb = client.get(
        "/api/v1/auth/callback",
        params={"code": code, "state": qs["state"][0]},
        follow_redirects=False,
    )
    assert cb.status_code == 403
    assert cb.headers.get("content-type", "").startswith("application/problem+json")
    assert not client.cookies.get("app_access_token")

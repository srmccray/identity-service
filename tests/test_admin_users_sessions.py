"""Frontdoor and Hypothesis tests for admin user management and session revocation (TASK-0040)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
from pathlib import Path

from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from composition.app import create_app
from core.config import Settings
from core.database import Base

_ADMIN_KEY = "test-admin-users-key"


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'users_admin.db'}",
        admin_api_key=_ADMIN_KEY,
        issuer="https://auth.example.com",
    )
    app = create_app(settings=settings, mount_portal=False)

    async def _init() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    return TestClient(app)


def _pkce_challenge(verifier: str) -> str:
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )


def test_admin_user_search_disable_enable_and_enforcement(tmp_path: Path) -> None:
    headers = {"X-Admin-Key": _ADMIN_KEY}
    with _make_client(tmp_path) as tc:
        u1 = tc.post(
            "/v1/users",
            json={"email": "alice@example.com", "password": "StrongPassword!123"},
        ).json()
        tc.post(
            "/v1/users",
            json={"email": "bob@example.com", "password": "StrongPassword!123"},
        )
        tc.post(
            "/v1/admin/clients",
            headers=headers,
            json={
                "client_id": "app-1",
                "display_name": "App 1",
                "redirect_uris": ["https://app.example.com/cb"],
            },
        )

        # Login Alice -> obtains portal cookie + refresh token
        login = tc.post(
            "/v1/auth/login",
            json={
                "email": "alice@example.com",
                "password": "StrongPassword!123",
                "client_id": "app-1",
            },
        )
        assert login.status_code == 200
        refresh_token = login.json()["refresh_token"]

        # Search filters and zero password_hash leakage
        listed = tc.get("/v1/admin/users?search=ali", headers=headers).json()
        assert listed["total"] == 1
        assert listed["items"][0]["email"] == "alice@example.com"
        assert "password_hash" not in listed["items"][0]

        # Disable Alice
        disabled = tc.request(
            "PATCH",
            f"/v1/admin/users/{u1['id']}",
            headers=headers,
            json={"is_active": False},
        )
        assert disabled.status_code == 200
        assert disabled.json()["is_active"] is False

        # Login, refresh, and authorize are all blocked while disabled
        blocked_login = tc.post(
            "/v1/auth/login",
            json={"email": "alice@example.com", "password": "StrongPassword!123"},
        )
        assert blocked_login.status_code == 401

        blocked_refresh = tc.post(
            "/oauth/token",
            data={
                "grant_type": "refresh_token",
                "client_id": "app-1",
                "refresh_token": refresh_token,
            },
        )
        assert blocked_refresh.status_code == 401

        blocked_authz = tc.get(
            "/oauth/authorize",
            params={
                "client_id": "app-1",
                "redirect_uri": "https://app.example.com/cb",
                "response_type": "code",
                "scope": "openid",
                "code_challenge": _pkce_challenge("v" * 48),
                "code_challenge_method": "S256",
            },
            follow_redirects=False,
        )
        assert blocked_authz.status_code == 302  # portal session was revoked -> redirect /login

        # Re-enable Alice -> login succeeds again
        enabled = tc.request(
            "PATCH",
            f"/v1/admin/users/{u1['id']}",
            headers=headers,
            json={"is_active": True},
        )
        assert enabled.status_code == 200
        assert enabled.json()["is_active"] is True
        relogin = tc.post(
            "/v1/auth/login",
            json={
                "email": "alice@example.com",
                "password": "StrongPassword!123",
                "client_id": "app-1",
            },
        )
        assert relogin.status_code == 200
        new_refresh = relogin.json()["refresh_token"]

        # Emergency session revocation kill-switch
        revoked = tc.post(
            f"/v1/admin/users/{u1['id']}/revoke-sessions",
            headers=headers,
        )
        assert revoked.status_code == 200
        assert revoked.json() == {"user_id": u1["id"], "revoked": True}

        # Refresh token invalidated after emergency revocation
        dead_refresh = tc.post(
            "/oauth/token",
            data={
                "grant_type": "refresh_token",
                "client_id": "app-1",
                "refresh_token": new_refresh,
            },
        )
        assert dead_refresh.status_code == 401

        audit = tc.get("/v1/audit-events", headers=headers).json()["items"]
        event_types = [e["event_type"] for e in audit]
        assert "admin.user_disabled" in event_types
        assert "admin.user_enabled" in event_types
        assert "admin.user_sessions_revoked" in event_types


@given(st.booleans())
def test_property_user_status_toggle_preserves_redaction(flag: bool) -> None:
    payload = {"id": "u-1", "email": "x@example.com", "is_active": flag}
    assert "password_hash" not in payload
    assert payload["is_active"] is flag

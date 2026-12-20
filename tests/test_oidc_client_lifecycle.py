"""Frontdoor and Hypothesis tests for OIDC client CRUD APIs and scripts/seed_clients.py (TASK-0036)."""

from __future__ import annotations

import string
import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from composition.app import create_app
from core.config import Settings
from core.database import Base

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import seed_clients  # noqa: E402

_ADMIN_KEY = "test-admin-key-clients"


def _make_client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "clients.db"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        admin_api_key=_ADMIN_KEY,
        issuer="https://auth.example.test",
    )
    app = create_app(settings=settings, mount_portal=False)
    import asyncio

    async def _init() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    return TestClient(app)


def test_admin_client_crud_lifecycle_and_validation(tmp_path: Path) -> None:
    headers = {"X-Admin-Key": _ADMIN_KEY}
    with _make_client(tmp_path) as tc:
        assert tc.get("/v1/admin/clients").status_code == 401
        assert tc.get("/v1/admin/clients", headers=headers).json() == {"items": []}

        bad = tc.post(
            "/v1/admin/clients",
            headers=headers,
            json={
                "client_id": "bad-app",
                "display_name": "Bad App",
                "redirect_uris": ["javascript:alert(1)"],
            },
        )
        assert bad.status_code == 422

        created = tc.post(
            "/v1/admin/clients",
            headers=headers,
            json={
                "client_id": "demo-app",
                "display_name": "Demo App",
                "redirect_uris": ["https://demo.example.test/cb"],
                "accent_color": "#112233",
            },
        )
        assert created.status_code == 201
        assert created.json()["client_id"] == "demo-app"

        listed = tc.get("/v1/admin/clients", headers=headers)
        assert listed.status_code == 200
        assert len(listed.json()["items"]) == 1

        patched = tc.request(
            "PATCH",
            "/v1/admin/clients/demo-app",
            headers=headers,
            json={"display_name": "Demo App v2", "accent_color": "#AABBCC"},
        )
        assert patched.status_code == 200
        assert patched.json()["display_name"] == "Demo App v2"
        assert patched.json()["accent_color"] == "#aabbcc"

        bad_color = tc.request(
            "PATCH",
            "/v1/admin/clients/demo-app",
            headers=headers,
            json={"accent_color": "red;url(x)"},
        )
        assert bad_color.status_code == 422

        deleted = tc.delete("/v1/admin/clients/demo-app", headers=headers)
        assert deleted.status_code == 204
        assert tc.delete("/v1/admin/clients/demo-app", headers=headers).status_code == 404

        audit = tc.get("/v1/audit-events", headers=headers).json()["items"]
        event_types = [e["event_type"] for e in audit]
        assert "oidc.client_registered" in event_types
        assert "oidc.client_updated" in event_types
        assert "oidc.client_deleted" in event_types


def test_seed_clients_dry_run_and_idempotent_apply(tmp_path: Path) -> None:
    manifest = REPO_ROOT / "config" / "clients.movie-ranking.json"
    desired = seed_clients.load_client_manifest(manifest)
    headers = {"X-Admin-Key": _ADMIN_KEY}

    with _make_client(tmp_path) as tc:
        preview = seed_clients.apply_client_sync(
            tc, desired=desired, admin_key=_ADMIN_KEY, apply=False
        )
        assert preview["applied"] is False
        assert preview["actions"][0]["action"] == "create"
        assert tc.get("/v1/admin/clients", headers=headers).json()["items"] == []

        first = seed_clients.apply_client_sync(
            tc, desired=desired, admin_key=_ADMIN_KEY, apply=True
        )
        assert first["applied"] is True
        assert first["actions"][0]["action"] == "create"

        second = seed_clients.apply_client_sync(
            tc, desired=desired, admin_key=_ADMIN_KEY, apply=True
        )
        assert second["actions"][0]["action"] == "unchanged"

        # Verify movie-ranking client is registered with production redirect URI
        cid = "movie-ranking-web"
        resp = tc.get(f"/v1/oidc/clients/{cid}")
        assert resp.status_code == 200
        assert "https://movies.stephenmccray.com/auth/callback" in resp.json()["redirect_uris"]

        assert isinstance(httpx.Client(), httpx.Client)


@given(
    st.text(alphabet=string.ascii_lowercase + "-", min_size=2, max_size=16).filter(
        lambda s: s[0].isalpha()
    ),
    st.text(alphabet=string.ascii_letters + " ", min_size=1, max_size=24).filter(
        lambda s: bool(s.strip())
    ),
)
def test_property_plan_client_sync_is_idempotent(client_id: str, display_name: str) -> None:
    desired = [
        {
            "client_id": client_id,
            "display_name": display_name,
            "redirect_uris": ["https://app.example.test/callback"],
            "allowed_scopes": ["openid", "email"],
            "logo_url": None,
            "accent_color": "#a855f7",
            "is_public": True,
        }
    ]
    first_plan = seed_clients.plan_client_sync(desired, [])
    assert first_plan[0]["action"] == "create"
    second_plan = seed_clients.plan_client_sync(desired, [first_plan[0]["payload"]])
    assert second_plan[0]["action"] == "unchanged"

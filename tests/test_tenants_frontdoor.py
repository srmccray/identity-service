"""Blackbox frontdoor tests for optional shared workspaces and invitations (TASK-0011, TASK-0027)."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient

from alembic import command
from authn.keyring import Ed25519Keyring
from composition.app import create_app
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def tenants_env(tmp_path: Path) -> Iterator[tuple[TestClient, str, list[dict[str, str]]]]:
    db_file = tmp_path / "tenants.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    delivered: list[dict[str, str]] = []

    def webhook_handler(request: httpx.Request) -> httpx.Response:
        delivered.append(
            {
                "url": str(request.url),
                "body": request.content.decode("utf-8"),
                "sig": request.headers.get("X-Identity-Signature", ""),
            }
        )
        return httpx.Response(200, json={"ok": True})

    admin_key = secrets.token_urlsafe(16)
    settings = Settings(
        _env_file=None,
        database_url=db_url,
        admin_api_key=admin_key,
    )
    keyring = Ed25519Keyring.generate(issuer="https://auth.example.test")
    app = create_app(
        settings=settings,
        keyring=keyring,
        webhook_http_transport=httpx.MockTransport(webhook_handler),
    )
    with TestClient(app) as client:
        yield client, admin_key, delivered


def _register_and_login(client: TestClient, email: str) -> tuple[str, str]:
    pw = f"Secret-{secrets.token_hex(6)}!"
    reg = client.post("/v1/users", json={"email": email, "password": pw})
    assert reg.status_code == 201
    user_id = reg.json()["id"]
    login = client.post("/v1/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    return user_id, login.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_workspace_lifecycle_invitations_isolation_and_removal_webhook(
    tenants_env: tuple[TestClient, str, list[dict[str, str]]],
) -> None:
    client, admin_key, delivered = tenants_env
    marcus_id, marcus_tok = _register_and_login(client, "marcus@example.com")
    elena_id, elena_tok = _register_and_login(client, "elena@example.com")
    _outsider_id, outsider_tok = _register_and_login(client, "outsider@example.com")

    # Register webhook subscriber for workspace.member_removed
    sub = client.post(
        "/v1/admin/webhooks",
        headers={"X-Admin-Key": admin_key},
        json={
            "url": "https://movies.example.test/webhooks/identity",
            "event_types": ["workspace.member_removed"],
        },
    )
    assert sub.status_code == 201

    # Personal user starts with zero workspaces
    assert client.get("/v1/workspaces", headers=_auth(marcus_tok)).json()["items"] == []

    # Create workspace -> Marcus assigned owner
    ws_resp = client.post(
        "/v1/workspaces",
        headers=_auth(marcus_tok),
        json={"name": "Friday Movie Club", "slug": "friday-movie-club"},
    )
    assert ws_resp.status_code == 201
    ws = ws_resp.json()
    ws_id = ws["id"]
    assert ws["role"] == "owner"

    # Duplicate slug rejected with 409
    dup = client.post(
        "/v1/workspaces",
        headers=_auth(marcus_tok),
        json={"name": "Duplicate", "slug": "friday-movie-club"},
    )
    assert dup.status_code == 409

    # Last owner cannot remove themselves
    last_owner = client.delete(
        f"/v1/workspaces/{ws_id}/members/{marcus_id}",
        headers=_auth(marcus_tok),
    )
    assert last_owner.status_code == 400

    # Invite Elena
    inv_resp = client.post(
        f"/v1/workspaces/{ws_id}/invitations",
        headers=_auth(marcus_tok),
        json={"email": "elena@example.com", "role": "editor"},
    )
    assert inv_resp.status_code == 201
    inv_token = inv_resp.json()["token"]
    assert inv_token.startswith("wsinv_")

    # Listing invitations never returns raw token
    inv_list = client.get(f"/v1/workspaces/{ws_id}/invitations", headers=_auth(marcus_tok))
    assert inv_list.status_code == 200
    assert "token" not in inv_list.json()["items"][0]

    # Wrong user cannot accept Elena's invite
    wrong = client.post(
        "/v1/workspaces/invitations/accept",
        headers=_auth(outsider_tok),
        json={"token": inv_token},
    )
    assert wrong.status_code == 400

    # Elena accepts invitation
    acc = client.post(
        "/v1/workspaces/invitations/accept",
        headers=_auth(elena_tok),
        json={"token": inv_token},
    )
    assert acc.status_code == 200
    assert acc.json()["role"] == "editor"

    # Replay fails with 400
    replay = client.post(
        "/v1/workspaces/invitations/accept",
        headers=_auth(elena_tok),
        json={"token": inv_token},
    )
    assert replay.status_code == 400

    # Outsider strictly isolated with 403
    assert (
        client.get(f"/v1/workspaces/{ws_id}/members", headers=_auth(outsider_tok)).status_code
        == 403
    )

    # Members visible to Elena and Marcus
    members = client.get(f"/v1/workspaces/{ws_id}/members", headers=_auth(elena_tok)).json()["items"]
    assert {m["user_id"]: m["role"] for m in members} == {marcus_id: "owner", elena_id: "editor"}

    # Remove Elena -> audit + webhook outbox dispatch
    rem = client.delete(f"/v1/workspaces/{ws_id}/members/{elena_id}", headers=_auth(marcus_tok))
    assert rem.status_code == 204
    dispatch = client.post(
        "/v1/admin/webhooks/dispatch",
        headers={"X-Admin-Key": admin_key},
    )
    assert dispatch.status_code == 200
    assert len(delivered) == 1
    assert "workspace.member_removed" in delivered[0]["body"]
    assert elena_id in delivered[0]["body"]

    verify = client.get("/v1/audit-events/verify", headers={"X-Admin-Key": admin_key})
    assert verify.status_code == 200
    assert verify.json()["valid"] is True

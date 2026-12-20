"""Blackbox frontdoor tests for password lifecycle and account deletion webhooks (TASK-0004)."""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from identity_client import verify_webhook_signature

from alembic import command
from authn.keyring import Ed25519Keyring
from composition.app import create_app
from core.config import Settings
from identity.email_port import InMemoryEmailSender
from identity.service import IdentityService


def _run_migrations(database_url: str) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


@pytest.fixture
def lifecycle_env(
    tmp_path: Path,
) -> Iterator[tuple[TestClient, str, InMemoryEmailSender, list[str], list[httpx.Request]]]:
    db_file = tmp_path / "lifecycle.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    _run_migrations(db_url)

    admin_key = secrets.token_urlsafe(24)
    email_sender = InMemoryEmailSender()
    revoked_users: list[str] = []
    delivered_requests: list[httpx.Request] = []

    async def _record_session_revocation(_session: object, user_id: str) -> None:
        revoked_users.append(user_id)

    def _webhook_handler(request: httpx.Request) -> httpx.Response:
        delivered_requests.append(request)
        return httpx.Response(200, json={"received": True})

    settings = Settings(
        database_url=db_url,
        admin_api_key=admin_key,
        issuer="https://auth.example.test",
    )
    keyring = Ed25519Keyring.generate(issuer=settings.issuer)
    app = create_app(
        settings=settings,
        keyring=keyring,
        email_sender=email_sender,
        revoke_sessions_fn=_record_session_revocation,
        webhook_http_transport=httpx.MockTransport(_webhook_handler),
    )
    with TestClient(app) as client:
        yield client, admin_key, email_sender, revoked_users, delivered_requests


def _bearer_headers(client: TestClient, user_id: str, email: str) -> dict[str, str]:
    keyring: Ed25519Keyring = client.app.state.keyring  # type: ignore[union-attr]
    token = keyring.mint_access_token(
        sub=user_id,
        aud="identity-service",
        email=email,
    )
    return {"Authorization": f"Bearer {token}"}


def test_google_born_user_sets_password_and_changes_with_revocation(
    lifecycle_env: tuple[TestClient, str, InMemoryEmailSender, list[str], list[httpx.Request]],
) -> None:
    client, admin_key, _, revoked_users, _ = lifecycle_env
    v1_user_id = str(uuid.uuid4())
    email = "elena.google@example.com"

    import_resp = client.post(
        "/v1/admin/migrations/users",
        headers={"X-Admin-Key": admin_key},
        json={
            "users": [
                {
                    "id": v1_user_id,
                    "email": email,
                    "hashed_password": None,
                    "google_id": "google-sub-1234",
                    "email_verified": True,
                }
            ]
        },
    )
    assert import_resp.status_code == 200
    assert import_resp.json()["imported"] == 1

    headers = _bearer_headers(client, v1_user_id, email)
    me_before = client.get("/v1/users/me", headers=headers)
    assert me_before.status_code == 200
    assert me_before.json()["has_password"] is False

    first_password = f"FirstPass-{secrets.token_hex(6)}!"
    set_resp = client.post(
        "/v1/users/me/password",
        headers=headers,
        json={"new_password": first_password},
    )
    assert set_resp.status_code == 200
    assert set_resp.json()["has_password"] is True
    assert revoked_users == []

    wrong_change = client.post(
        "/v1/users/me/password",
        headers=headers,
        json={
            "current_password": f"Wrong-{secrets.token_hex(4)}",
            "new_password": f"SecondPass-{secrets.token_hex(6)}!",
        },
    )
    assert wrong_change.status_code == 401

    second_password = f"SecondPass-{secrets.token_hex(6)}!"
    ok_change = client.post(
        "/v1/users/me/password",
        headers=headers,
        json={"current_password": first_password, "new_password": second_password},
    )
    assert ok_change.status_code == 200
    assert revoked_users == [v1_user_id]

    async def _verify_login() -> str:
        sessionmaker = client.app.state.sessionmaker  # type: ignore[union-attr]
        svc = IdentityService()
        async with sessionmaker() as session:
            async with session.begin():
                profile = await svc.authenticate_password(
                    session, email=email, password=second_password
                )
                return profile.id

    import asyncio

    assert asyncio.run(_verify_login()) == v1_user_id


def test_password_reset_is_non_enumerating_single_use_and_rejects_expired(
    lifecycle_env: tuple[TestClient, str, InMemoryEmailSender, list[str], list[httpx.Request]],
) -> None:
    client, _, email_sender, revoked_users, _ = lifecycle_env
    initial_pw = f"Initial-{secrets.token_hex(6)}!"
    reg = client.post(
        "/v1/users",
        json={"email": "reset.user@example.com", "password": initial_pw},
    )
    assert reg.status_code == 201
    user_id = reg.json()["id"]

    unknown_resp = client.post(
        "/v1/auth/password-reset/request",
        json={"email": "nobody.missing@example.com"},
    )
    assert unknown_resp.status_code == 202
    assert email_sender.sent_messages == []

    req_resp = client.post(
        "/v1/auth/password-reset/request",
        json={"email": "reset.user@example.com"},
    )
    assert req_resp.status_code == 202
    assert len(email_sender.sent_messages) == 1
    reset_token = email_sender.sent_messages[0]["reset_token"]

    updated_pw = f"Updated-{secrets.token_hex(6)}!"
    confirm_resp = client.post(
        "/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": updated_pw},
    )
    assert confirm_resp.status_code == 200
    assert revoked_users == [user_id]

    replay_resp = client.post(
        "/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": f"Again-{secrets.token_hex(6)}!"},
    )
    assert replay_resp.status_code == 400

    async def _issue_expired_and_confirm() -> None:
        sessionmaker = client.app.state.sessionmaker  # type: ignore[union-attr]
        password_svc = client.app.state.password_service  # type: ignore[union-attr]
        past = datetime.now(timezone.utc) - timedelta(minutes=45)
        async with sessionmaker() as session:
            async with session.begin():
                await password_svc.request_password_reset(
                    session,
                    email="reset.user@example.com",
                    ttl_minutes=5,
                    now=past,
                )

    import asyncio

    asyncio.run(_issue_expired_and_confirm())
    expired_token = email_sender.sent_messages[1]["reset_token"]
    expired_resp = client.post(
        "/v1/auth/password-reset/confirm",
        json={"token": expired_token, "new_password": f"TooLate-{secrets.token_hex(6)}!"},
    )
    assert expired_resp.status_code == 400


def test_delete_user_account_revokes_audits_and_dispatches_signed_webhook(
    lifecycle_env: tuple[TestClient, str, InMemoryEmailSender, list[str], list[httpx.Request]],
) -> None:
    client, admin_key, _, revoked_users, delivered_requests = lifecycle_env
    reg = client.post(
        "/v1/users",
        json={"email": "delete.me@example.com", "password": f"Pass-{secrets.token_hex(6)}!"},
    )
    assert reg.status_code == 201
    user_id = reg.json()["id"]

    hook_resp = client.post(
        "/v1/admin/webhooks",
        headers={"X-Admin-Key": admin_key},
        json={"url": "https://movies.example.test/webhooks/identity", "event_types": ["user.deleted"]},
    )
    assert hook_resp.status_code == 201
    webhook_secret = hook_resp.json()["signing_secret"]

    headers = _bearer_headers(client, user_id, "delete.me@example.com")
    del_resp = client.delete("/v1/users/me", headers=headers)
    assert del_resp.status_code == 204
    assert revoked_users == [user_id]

    after_resp = client.get("/v1/users/me", headers=headers)
    assert after_resp.status_code == 404

    verify_resp = client.get("/v1/audit-events/verify", headers={"X-Admin-Key": admin_key})
    assert verify_resp.status_code == 200
    assert verify_resp.json()["valid"] is True

    dispatch_resp = client.post(
        "/v1/admin/webhooks/dispatch",
        headers={"X-Admin-Key": admin_key},
    )
    assert dispatch_resp.status_code == 200
    assert dispatch_resp.json()["delivered"] == 1
    assert len(delivered_requests) == 1

    outbound = delivered_requests[0]
    sig_header = outbound.headers["X-Identity-Signature"]
    verified_event = verify_webhook_signature(
        webhook_secret,
        outbound.content,
        sig_header,
    )
    assert verified_event.event_type == "user.deleted"
    assert verified_event.data["sub"] == user_id
    assert verified_event.data["user_id"] == user_id

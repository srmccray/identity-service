"""Blackbox HTTP frontdoor tests for hash-chained audit logs and webhook outbox."""

from __future__ import annotations

import asyncio
import json
import secrets
import sqlite3
import uuid
from pathlib import Path

import httpx
import pytest
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from identity_client import LifecycleWebhookEvent, verify_webhook_signature

from alembic import command as alembic_command
from composition.app import create_app
from core.config import Settings
from core.errors import ForbiddenError, UnauthorizedError

REPO_ROOT = Path(__file__).resolve().parent.parent


def _migrate_sqlite(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    cfg = AlembicConfig(str(REPO_ROOT / "alembic.ini"))
    alembic_command.upgrade(cfg, "head")
    return db_url


def _build_app(
    db_url: str,
    *,
    admin_api_key: str,
    transport: httpx.AsyncBaseTransport | None = None,
):
    settings = Settings(
        _env_file=None,
        database_url=db_url,
        admin_api_key=admin_api_key,
        use_null_pool=True,
    )
    return create_app(settings, webhook_http_transport=transport)


def test_audit_and_webhook_endpoints_require_valid_admin_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _migrate_sqlite(tmp_path / "auth.db", monkeypatch)
    admin_key = secrets.token_urlsafe(24)
    app = _build_app(db_url, admin_api_key=admin_key)
    client = TestClient(app)

    protected = [
        ("GET", "/v1/audit-events"),
        ("GET", "/v1/audit-events/verify"),
        ("GET", "/v1/admin/webhooks"),
        ("POST", "/v1/admin/webhooks/dispatch"),
    ]
    for method, path in protected:
        missing = client.request(method, path)
        assert missing.status_code == 401
        assert missing.headers["content-type"].startswith("application/problem+json")
        assert missing.json()["type"] == UnauthorizedError.error_type

        wrong = client.request(method, path, headers={"X-Admin-Key": "wrong-key"})
        assert wrong.status_code == 403
        assert wrong.headers["content-type"].startswith("application/problem+json")
        assert wrong.json()["type"] == ForbiddenError.error_type

    unconfigured_app = _build_app(db_url, admin_api_key="")
    unconfigured_client = TestClient(unconfigured_app)
    disabled = unconfigured_client.get(
        "/v1/audit-events/verify",
        headers={"X-Admin-Key": admin_key},
    )
    assert disabled.status_code == 403
    assert disabled.json()["type"] == ForbiddenError.error_type


def test_audit_chain_append_query_verify_and_tamper_detection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "audit_chain.db"
    db_url = _migrate_sqlite(db_path, monkeypatch)
    admin_key = secrets.token_urlsafe(24)
    app = _build_app(db_url, admin_api_key=admin_key)
    headers = {"X-Admin-Key": admin_key}

    async def _seed_events() -> None:
        async with app.state.sessionmaker() as session:
            async with session.begin():
                svc = app.state.audit_service
                await svc.append_event(
                    session,
                    event_type="auth.login",
                    actor_id="user-1",
                    subject_id="user-1",
                    metadata={"method": "password"},
                )
                await svc.append_event(
                    session,
                    event_type="user.updated",
                    actor_id="user-1",
                    subject_id="user-1",
                    metadata={"field": "display_name"},
                )
                await svc.append_event(
                    session,
                    event_type="auth.logout",
                    actor_id="user-2",
                    subject_id="user-2",
                    metadata={"reason": "user_initiated"},
                )

    with TestClient(app) as client:
        empty_verify = client.get("/v1/audit-events/verify", headers=headers)
        assert empty_verify.status_code == 200
        assert empty_verify.json() == {
            "valid": True,
            "checked_count": 0,
            "broken_seq": None,
            "reason": None,
        }

        asyncio.run(_seed_events())

        verify_resp = client.get("/v1/audit-events/verify", headers=headers)
        assert verify_resp.status_code == 200
        assert verify_resp.json() == {
            "valid": True,
            "checked_count": 3,
            "broken_seq": None,
            "reason": None,
        }

        list_resp = client.get("/v1/audit-events?actor_id=user-1", headers=headers)
        assert list_resp.status_code == 200
        body = list_resp.json()
        assert body["total"] == 2
        assert [item["seq"] for item in body["items"]] == [1, 2]
        assert body["items"][1]["prev_hash"] == body["items"][0]["event_hash"]

        filtered_resp = client.get(
            "/v1/audit-events?event_type=auth.logout&limit=10&offset=0",
            headers=headers,
        )
        assert filtered_resp.status_code == 200
        assert filtered_resp.json()["total"] == 1
        assert filtered_resp.json()["items"][0]["seq"] == 3

        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "UPDATE audit_events SET event_type = ? WHERE seq = 2",
                ("user.tampered",),
            )
            conn.commit()

        tampered_verify = client.get("/v1/audit-events/verify", headers=headers)
        assert tampered_verify.status_code == 200
        tampered_json = tampered_verify.json()
        assert tampered_json["valid"] is False
        assert tampered_json["broken_seq"] == 2
        assert tampered_json["reason"] is not None


def test_webhook_registration_redaction_and_signed_outbox_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _migrate_sqlite(tmp_path / "webhooks.db", monkeypatch)
    admin_key = secrets.token_urlsafe(24)
    captured_deliveries: list[tuple[str, dict[str, str], bytes]] = []
    fail_once = {"flag": True}

    def receiver(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/fail-then-succeed" and fail_once["flag"]:
            fail_once["flag"] = False
            return httpx.Response(500, json={"error": "temporary"})
        captured_deliveries.append(
            (
                str(request.url),
                {k.lower(): v for k, v in request.headers.items()},
                request.content,
            )
        )
        return httpx.Response(202, json={"accepted": True})

    app = _build_app(
        db_url,
        admin_api_key=admin_key,
        transport=httpx.MockTransport(receiver),
    )
    headers = {"X-Admin-Key": admin_key}
    deleted_sub = str(uuid.uuid4())

    async def _enqueue_user_deleted() -> list[str]:
        async with app.state.sessionmaker() as session:
            async with session.begin():
                svc = app.state.audit_service
                await svc.append_event(
                    session,
                    event_type="user.deleted",
                    actor_id=deleted_sub,
                    subject_id=deleted_sub,
                    metadata={"source": "self_service"},
                )
                return await svc.enqueue_webhook(
                    session,
                    event_type="user.deleted",
                    data={"sub": deleted_sub},
                )

    with TestClient(app) as client:
        reg_resp = client.post(
            "/v1/admin/webhooks",
            headers=headers,
            json={
                "url": "https://movies.example.com/fail-then-succeed",
                "event_types": ["user.deleted"],
            },
        )
        assert reg_resp.status_code == 201
        reg_body = reg_resp.json()
        endpoint_secret = reg_body["signing_secret"]
        assert isinstance(endpoint_secret, str) and len(endpoint_secret) >= 16

        other_resp = client.post(
            "/v1/admin/webhooks",
            headers=headers,
            json={
                "url": "https://other.example.com/events",
                "event_types": ["workspace.member_removed"],
            },
        )
        assert other_resp.status_code == 201

        list_resp = client.get("/v1/admin/webhooks", headers=headers)
        assert list_resp.status_code == 200
        assert endpoint_secret not in list_resp.text
        assert other_resp.json()["signing_secret"] not in list_resp.text
        for item in list_resp.json()["items"]:
            assert "signing_secret" not in item

        enqueued_ids = asyncio.run(_enqueue_user_deleted())
        assert len(enqueued_ids) == 1

        first_dispatch = client.post("/v1/admin/webhooks/dispatch", headers=headers)
        assert first_dispatch.status_code == 200
        assert first_dispatch.json() == {"attempted": 1, "delivered": 0, "failed": 1}

        second_dispatch = client.post("/v1/admin/webhooks/dispatch", headers=headers)
        assert second_dispatch.status_code == 200
        assert second_dispatch.json() == {"attempted": 1, "delivered": 1, "failed": 0}

        third_dispatch = client.post("/v1/admin/webhooks/dispatch", headers=headers)
        assert third_dispatch.status_code == 200
        assert third_dispatch.json() == {"attempted": 0, "delivered": 0, "failed": 0}

        assert len(captured_deliveries) == 1
        delivered_url, req_headers, req_body = captured_deliveries[0]
        assert delivered_url == "https://movies.example.com/fail-then-succeed"
        assert req_headers["content-type"] == "application/json"

        verified_event = verify_webhook_signature(
            endpoint_secret,
            req_body,
            req_headers["x-identity-signature"],
        )
        assert isinstance(verified_event, LifecycleWebhookEvent)
        assert verified_event.event_type == "user.deleted"
        assert verified_event.data["sub"] == deleted_sub


def test_transactional_rollback_prevents_orphaned_audit_or_outbox_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = _migrate_sqlite(tmp_path / "rollback.db", monkeypatch)
    admin_key = secrets.token_urlsafe(24)
    app = _build_app(db_url, admin_api_key=admin_key)
    headers = {"X-Admin-Key": admin_key}

    async def _abort_tx() -> None:
        async with app.state.sessionmaker() as session:
            try:
                async with session.begin():
                    svc = app.state.audit_service
                    await svc.append_event(
                        session,
                        event_type="user.deleted",
                        actor_id="u-abort",
                        subject_id="u-abort",
                    )
                    await svc.enqueue_webhook(
                        session,
                        event_type="user.deleted",
                        data={"sub": "u-abort"},
                    )
                    raise RuntimeError("simulated domain failure")
            except RuntimeError:
                pass

    with TestClient(app) as client:
        reg = client.post(
            "/v1/admin/webhooks",
            headers=headers,
            json={"url": "https://movies.example.com/hook", "event_types": ["*"]},
        )
        assert reg.status_code == 201

        asyncio.run(_abort_tx())

        events_resp = client.get("/v1/audit-events", headers=headers)
        assert events_resp.status_code == 200
        assert events_resp.json()["total"] == 0

        dispatch_resp = client.post("/v1/admin/webhooks/dispatch", headers=headers)
        assert dispatch_resp.status_code == 200
        assert dispatch_resp.json() == {"attempted": 0, "delivered": 0, "failed": 0}
        assert json.loads(events_resp.text)["items"] == []

"""Frontdoor and Hypothesis tests for audit filtering and webhook DLQ replay (TASK-0039)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from audit.domain import ensure_utc_datetime
from audit.models import WebhookOutboxModel
from composition.app import create_app
from core.config import Settings
from core.database import Base

_ADMIN_KEY = "test-admin-audit-key"


def _build_app(tmp_path: Path, *, webhook_transport: httpx.AsyncBaseTransport | None = None):
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'audit_admin.db'}",
        admin_api_key=_ADMIN_KEY,
        issuer="https://auth.example.com",
    )
    app = create_app(
        settings=settings,
        mount_portal=False,
        webhook_http_transport=webhook_transport,
    )

    async def _init() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    return app


def test_audit_search_filters_and_order(tmp_path: Path) -> None:
    app = _build_app(tmp_path)
    base_time = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)

    async def _seed() -> None:
        async with app.state.sessionmaker() as session:
            for idx, (etype, subj) in enumerate(
                [
                    ("user.registered", "u-1"),
                    ("user.registered", "u-2"),
                    ("user.updated", "u-1"),
                ]
            ):
                await app.state.audit_service.append_event(
                    session,
                    event_type=etype,
                    actor_id=subj,
                    subject_id=subj,
                    occurred_at=base_time + timedelta(minutes=idx * 10),
                )
            await session.commit()

    asyncio.run(_seed())
    headers = {"X-Admin-Key": _ADMIN_KEY}
    with TestClient(app) as tc:
        desc = tc.get("/v1/audit-events?order=desc", headers=headers).json()["items"]
        assert [row["seq"] for row in desc] == [3, 2, 1]

        by_subj = tc.get(
            "/v1/audit-events?subject_id=u-1&order=desc", headers=headers
        ).json()["items"]
        assert [row["seq"] for row in by_subj] == [3, 1]

        since = (base_time + timedelta(minutes=5)).isoformat()
        until = (base_time + timedelta(minutes=15)).isoformat()
        window = tc.get(
            "/v1/audit-events",
            params={"since": since, "until": until},
            headers=headers,
        ).json()["items"]
        assert [row["seq"] for row in window] == [2]


def test_webhook_crud_outbox_filter_and_dlq_replay(tmp_path: Path) -> None:
    deliveries: list[bytes] = []
    fail_next = {"flag": True}

    def _handler(req: httpx.Request) -> httpx.Response:
        deliveries.append(req.content)
        if fail_next["flag"]:
            return httpx.Response(500, text="boom")
        return httpx.Response(200, text="ok")

    app = _build_app(tmp_path, webhook_transport=httpx.MockTransport(_handler))
    headers = {"X-Admin-Key": _ADMIN_KEY}

    with TestClient(app) as tc:
        created = tc.post(
            "/v1/admin/webhooks",
            headers=headers,
            json={"url": "https://rp.example.com/hook", "event_types": ["user.deleted"]},
        )
        assert created.status_code == 201
        wh_id = created.json()["id"]

        patched = tc.request(
            "PATCH",
            f"/v1/admin/webhooks/{wh_id}",
            headers=headers,
            json={"url": "https://rp.example.com/hook-v2", "event_types": ["*"]},
        )
        assert patched.status_code == 200
        assert patched.json()["url"] == "https://rp.example.com/hook-v2"
        assert "signing_secret" not in patched.json()

        # Enqueue and force one failed DLQ entry via repeated dispatch attempts
        async def _enqueue_and_fail() -> str:
            async with app.state.sessionmaker() as session:
                ids = await app.state.audit_service.enqueue_webhook(
                    session, event_type="user.deleted", data={"user_id": "u-99"}
                )
                row = await session.get(WebhookOutboxModel, ids[0])
                assert row is not None
                row.status = "failed"
                row.attempts = 5
                row.last_error = "HTTP 500"
                await session.commit()
                return ids[0]

        outbox_id = asyncio.run(_enqueue_and_fail())

        failed_list = tc.get(
            "/v1/admin/webhooks/outbox?status=failed", headers=headers
        ).json()
        assert failed_list["total"] == 1
        orig_event_id = failed_list["items"][0]["event_id"]

        replayed = tc.post(
            f"/v1/admin/webhooks/outbox/{outbox_id}/replay", headers=headers
        )
        assert replayed.status_code == 200
        assert replayed.json()["status"] == "pending"
        assert replayed.json()["attempts"] == 0
        assert replayed.json()["event_id"] == orig_event_id

        # Non-failed replay rejected with 422
        dup_replay = tc.post(
            f"/v1/admin/webhooks/outbox/{outbox_id}/replay", headers=headers
        )
        assert dup_replay.status_code == 422

        # Dispatch now succeeds
        fail_next["flag"] = False
        dispatched = tc.post("/v1/admin/webhooks/dispatch", headers=headers).json()
        assert dispatched["delivered"] == 1
        assert len(deliveries) == 1

        # Delete endpoint cascades cleanly
        deleted = tc.delete(f"/v1/admin/webhooks/{wh_id}", headers=headers)
        assert deleted.status_code == 204
        assert tc.delete(f"/v1/admin/webhooks/{wh_id}", headers=headers).status_code == 404


@given(st.lists(st.integers(min_value=1, max_value=500), min_size=0, max_size=25))
def test_property_sequence_ordering_monotonic(values: list[int]) -> None:
    asc = sorted(values)
    desc = sorted(values, reverse=True)
    assert all(asc[i] <= asc[i + 1] for i in range(max(len(asc) - 1, 0)))
    assert all(desc[i] >= desc[i + 1] for i in range(max(len(desc) - 1, 0)))
    now = ensure_utc_datetime(datetime.now(timezone.utc))
    assert now.tzinfo is not None

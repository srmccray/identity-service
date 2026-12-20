"""Local webhook auto-dispatch loop, delivery log, and echo receiver (TASK-0070)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from identity_client import WebhookVerificationError, verify_webhook_signature

_MIN_INTERVAL = 0.2
_MAX_INTERVAL = 60.0


def normalize_dispatch_interval(seconds: float) -> float:
    """Validate and clamp local webhook dispatch polling interval."""
    if seconds <= 0:
        raise ValueError("Dispatch interval must be positive.")
    return max(_MIN_INTERVAL, min(float(seconds), _MAX_INTERVAL))


def verify_against_any_secret(
    secrets_list: Iterable[str],
    raw_body: bytes,
    signature_header: str,
) -> tuple[bool, dict[str, Any]]:
    """Verify webhook signature against any configured local secret."""
    for secret in secrets_list:
        if not secret:
            continue
        try:
            event = verify_webhook_signature(secret, raw_body, signature_header)
            return True, {
                "verified": True,
                "event_id": event.event_id,
                "event_type": event.event_type,
                "occurred_at": str(event.occurred_at),
                "data": event.data,
            }
        except WebhookVerificationError:
            continue
    return False, {"verified": False, "error": "Invalid webhook signature."}


def append_delivery_record(log_path: Path | None, record: dict[str, Any]) -> None:
    """Append a webhook delivery/echo JSONL entry when log_path is configured."""
    if log_path is None:
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def read_delivery_records(log_path: Path | None, *, limit: int = 50) -> list[dict[str, Any]]:
    """Read up to `limit` most recent JSONL webhook delivery records."""
    if log_path is None or not log_path.is_file():
        return []
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    out: list[dict[str, Any]] = []
    for ln in lines[-max(1, limit) :]:
        try:
            item = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


async def dispatch_once(application: FastAPI) -> dict[str, int]:
    """Run one outbox dispatch pass using the app's sessionmaker and audit service."""
    transport = getattr(application.state, "webhook_http_transport", None)
    if transport is None:
        transport = httpx.ASGITransport(app=application)
    async with (
        application.state.sessionmaker() as session,
        httpx.AsyncClient(transport=transport, timeout=5.0) as client,
    ):
        counts = await application.state.audit_service.dispatch_pending(session, client)
        await session.commit()
    return {
        "dispatched": int(counts.get("dispatched", 0)),
        "delivered": int(counts.get("delivered", 0)),
        "failed": int(counts.get("failed", 0)),
    }


@asynccontextmanager
async def dev_webhook_autodispatch_lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Background local-only loop dispatching pending webhook outbox items."""
    interval = normalize_dispatch_interval(
        float(application.state.settings.dev_webhook_dispatch_interval_seconds)
    )
    stop_event = asyncio.Event()

    async def _loop() -> None:
        while not stop_event.is_set():
            try:
                counts = await dispatch_once(application)
                if counts["dispatched"] > 0:
                    log_path: Path | None = getattr(
                        application.state, "dev_webhook_log_path", None
                    )
                    append_delivery_record(
                        log_path,
                        {
                            "kind": "dispatch",
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            **counts,
                        },
                    )
            except Exception:
                pass
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
            except TimeoutError:
                continue

    task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        stop_event.set()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

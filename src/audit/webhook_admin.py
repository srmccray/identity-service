"""Admin operations for webhook endpoints and outbox DLQ inspection/replay."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.domain import normalize_occurred_at
from audit.models import WebhookEndpointModel, WebhookOutboxModel
from core.errors import NotFoundError, ValidationDomainError


def _validate_url(url: str) -> str:
    cleaned = url.strip()
    parts = urlsplit(cleaned)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValidationDomainError("Webhook URL must be a valid http or https URL.")
    return cleaned


def _normalize_types(event_types: list[str]) -> list[str]:
    cleaned = [item.strip() for item in event_types if isinstance(item, str) and item.strip()]
    if not cleaned:
        raise ValidationDomainError("At least one subscribed event_type is required.")
    return list(dict.fromkeys(cleaned))


def _serialize_endpoint(row: WebhookEndpointModel) -> dict[str, Any]:
    return {
        "id": row.id,
        "url": row.url,
        "event_types": json.loads(row.event_types_json),
        "is_active": row.is_active,
        "created_at": normalize_occurred_at(row.created_at),
    }


def _serialize_outbox(row: WebhookOutboxModel) -> dict[str, Any]:
    return {
        "id": row.id,
        "endpoint_id": row.endpoint_id,
        "event_id": row.event_id,
        "event_type": row.event_type,
        "status": row.status,
        "attempts": row.attempts,
        "last_error": row.last_error,
        "created_at": normalize_occurred_at(row.created_at),
        "delivered_at": (
            normalize_occurred_at(row.delivered_at) if row.delivered_at is not None else None
        ),
    }


async def update_webhook_endpoint(
    session: AsyncSession,
    *,
    endpoint_id: str,
    url: str | None = None,
    event_types: list[str] | None = None,
    is_active: bool | None = None,
) -> dict[str, Any]:
    """Update a registered webhook endpoint and return redacted metadata."""
    row = await session.get(WebhookEndpointModel, endpoint_id)
    if row is None:
        raise NotFoundError(f"Webhook endpoint '{endpoint_id}' was not found.")
    if url is not None:
        row.url = _validate_url(url)
    if event_types is not None:
        row.event_types_json = json.dumps(_normalize_types(event_types))
    if is_active is not None:
        row.is_active = bool(is_active)
    await session.flush()
    return _serialize_endpoint(row)


async def delete_webhook_endpoint(session: AsyncSession, *, endpoint_id: str) -> None:
    """Delete a webhook endpoint and its queued outbox deliveries."""
    row = await session.get(WebhookEndpointModel, endpoint_id)
    if row is None:
        raise NotFoundError(f"Webhook endpoint '{endpoint_id}' was not found.")
    await session.execute(
        delete(WebhookOutboxModel).where(WebhookOutboxModel.endpoint_id == endpoint_id)
    )
    await session.delete(row)
    await session.flush()


async def list_webhook_outbox(
    session: AsyncSession,
    *,
    status: str | None = None,
    endpoint_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Return paginated webhook outbox rows filtered optionally by status or endpoint_id."""
    filters = []
    if status is not None:
        cleaned_status = status.strip().lower()
        if cleaned_status not in {"pending", "delivered", "failed"}:
            raise ValidationDomainError("status must be one of: pending, delivered, failed.")
        filters.append(WebhookOutboxModel.status == cleaned_status)
    if endpoint_id is not None:
        filters.append(WebhookOutboxModel.endpoint_id == endpoint_id)

    count_stmt = select(func.count()).select_from(WebhookOutboxModel).where(*filters)
    total = int((await session.execute(count_stmt)).scalar_one())

    stmt = (
        select(WebhookOutboxModel)
        .where(*filters)
        .order_by(WebhookOutboxModel.created_at.desc(), WebhookOutboxModel.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [_serialize_outbox(row) for row in rows], total


async def replay_webhook_outbox_item(
    session: AsyncSession,
    *,
    outbox_id: str,
    audit_service: Any | None = None,
    occurred_at: datetime | None = None,
) -> dict[str, Any]:
    """Reset a failed DLQ outbox item back to pending while preserving event_id/payload."""
    row = await session.get(WebhookOutboxModel, outbox_id)
    if row is None:
        raise NotFoundError(f"Webhook outbox item '{outbox_id}' was not found.")
    if row.status != "failed":
        raise ValidationDomainError(
            f"Only failed outbox items can be replayed (current status: '{row.status}')."
        )
    row.status = "pending"
    row.attempts = 0
    row.last_error = None
    await session.flush()
    if audit_service is not None:
        await audit_service.append_event(
            session,
            event_type="webhook.outbox_replayed",
            subject_id=row.id,
            metadata={"endpoint_id": row.endpoint_id, "event_id": row.event_id},
            occurred_at=occurred_at,
        )
    return _serialize_outbox(row)

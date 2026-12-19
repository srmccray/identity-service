"""Application service for hash-chained audit logging and transactional webhook outbox."""

from __future__ import annotations

import json
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.domain import (
    GENESIS_HASH,
    AuditEventRecord,
    ChainVerificationResult,
    build_signed_webhook_headers,
    compute_event_hash,
    ensure_utc_datetime,
    normalize_occurred_at,
    verify_hash_chain,
)
from audit.models import AuditEventModel, WebhookEndpointModel, WebhookOutboxModel
from core.errors import ValidationDomainError


def _to_audit_record(row: AuditEventModel) -> AuditEventRecord:
    metadata = json.loads(row.metadata_json) if row.metadata_json else {}
    return AuditEventRecord(
        seq=row.seq,
        event_type=row.event_type,
        actor_id=row.actor_id,
        subject_id=row.subject_id,
        metadata=metadata,
        occurred_at=ensure_utc_datetime(row.occurred_at),
        prev_hash=row.prev_hash,
        event_hash=row.event_hash,
    )


def _validate_webhook_url(url: str) -> str:
    cleaned = url.strip()
    parts = urlsplit(cleaned)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValidationDomainError("Webhook URL must be a valid http or https URL.")
    return cleaned


def _normalize_event_types(event_types: list[str]) -> list[str]:
    cleaned = [item.strip() for item in event_types if isinstance(item, str) and item.strip()]
    if not cleaned:
        raise ValidationDomainError("At least one subscribed event_type is required.")
    return list(dict.fromkeys(cleaned))


class AuditOutboxService:
    """Coordinates hash-chained audit writes and transactional webhook outbox dispatch."""

    async def append_event(
        self,
        session: AsyncSession,
        *,
        event_type: str,
        actor_id: str | None = None,
        subject_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        occurred_at: datetime | None = None,
    ) -> AuditEventRecord:
        """Append a hash-chained security event within the caller's transaction."""
        latest_stmt = select(AuditEventModel).order_by(AuditEventModel.seq.desc()).limit(1)
        latest = (await session.execute(latest_stmt)).scalar_one_or_none()

        next_seq = 1 if latest is None else latest.seq + 1
        prev_hash = GENESIS_HASH if latest is None else latest.event_hash
        timestamp = (
            ensure_utc_datetime(occurred_at)
            if occurred_at is not None
            else datetime.now(timezone.utc)
        )
        meta = dict(metadata) if metadata is not None else {}
        event_hash = compute_event_hash(
            prev_hash=prev_hash,
            seq=next_seq,
            event_type=event_type,
            actor_id=actor_id,
            subject_id=subject_id,
            metadata=meta,
            occurred_at=timestamp,
        )

        row = AuditEventModel(
            seq=next_seq,
            prev_hash=prev_hash,
            event_hash=event_hash,
            event_type=event_type,
            actor_id=actor_id,
            subject_id=subject_id,
            metadata_json=json.dumps(meta, sort_keys=True, separators=(",", ":")),
            occurred_at=timestamp,
        )
        session.add(row)
        await session.flush()

        return AuditEventRecord(
            seq=row.seq,
            event_type=row.event_type,
            actor_id=row.actor_id,
            subject_id=row.subject_id,
            metadata=meta,
            occurred_at=timestamp,
            prev_hash=row.prev_hash,
            event_hash=row.event_hash,
        )

    async def enqueue_webhook(
        self,
        session: AsyncSession,
        *,
        event_type: str,
        data: dict[str, Any],
        event_id: str | None = None,
        occurred_at: datetime | None = None,
    ) -> list[str]:
        """Enqueue outbox deliveries for active matching endpoints in the caller's tx."""
        resolved_event_id = event_id or str(uuid.uuid4())
        timestamp = (
            ensure_utc_datetime(occurred_at)
            if occurred_at is not None
            else datetime.now(timezone.utc)
        )
        payload = {
            "event_id": resolved_event_id,
            "event_type": event_type,
            "occurred_at": normalize_occurred_at(timestamp),
            "data": data,
        }
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))

        endpoints_stmt = (
            select(WebhookEndpointModel)
            .where(WebhookEndpointModel.is_active.is_(True))
            .order_by(WebhookEndpointModel.created_at.asc(), WebhookEndpointModel.id.asc())
        )
        endpoints = (await session.execute(endpoints_stmt)).scalars().all()

        created_ids: list[str] = []
        for endpoint in endpoints:
            subscribed = set(json.loads(endpoint.event_types_json))
            if "*" not in subscribed and event_type not in subscribed:
                continue
            outbox_id = str(uuid.uuid4())
            session.add(
                WebhookOutboxModel(
                    id=outbox_id,
                    endpoint_id=endpoint.id,
                    event_id=resolved_event_id,
                    event_type=event_type,
                    payload_json=payload_json,
                    status="pending",
                    attempts=0,
                    created_at=timestamp,
                )
            )
            created_ids.append(outbox_id)

        await session.flush()
        return created_ids

    async def list_events(
        self,
        session: AsyncSession,
        *,
        event_type: str | None = None,
        actor_id: str | None = None,
        subject_id: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        order: str = "asc",
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditEventRecord], int]:
        """Return paginated audit events filtered by event, actor, subject, and time window."""
        if order not in {"asc", "desc"}:
            raise ValidationDomainError("order must be 'asc' or 'desc'.")
        filters = []
        if event_type is not None:
            filters.append(AuditEventModel.event_type == event_type)
        if actor_id is not None:
            filters.append(AuditEventModel.actor_id == actor_id)
        if subject_id is not None:
            filters.append(AuditEventModel.subject_id == subject_id)
        if since is not None:
            filters.append(AuditEventModel.occurred_at >= ensure_utc_datetime(since))
        if until is not None:
            filters.append(AuditEventModel.occurred_at <= ensure_utc_datetime(until))

        count_stmt = select(func.count()).select_from(AuditEventModel).where(*filters)
        total = int((await session.execute(count_stmt)).scalar_one())

        ordering = AuditEventModel.seq.desc() if order == "desc" else AuditEventModel.seq.asc()
        query_stmt = (
            select(AuditEventModel)
            .where(*filters)
            .order_by(ordering)
            .limit(limit)
            .offset(offset)
        )
        rows = (await session.execute(query_stmt)).scalars().all()
        return [_to_audit_record(row) for row in rows], total

    async def verify_chain(self, session: AsyncSession) -> ChainVerificationResult:
        """Load all audit events in sequence order and verify cryptographic integrity."""
        stmt = select(AuditEventModel).order_by(
            AuditEventModel.seq.asc(),
            AuditEventModel.id.asc(),
        )
        rows = (await session.execute(stmt)).scalars().all()
        records = [_to_audit_record(row) for row in rows]
        return verify_hash_chain(records)

    async def register_endpoint(
        self,
        session: AsyncSession,
        *,
        url: str,
        event_types: list[str],
        signing_secret: str | None = None,
    ) -> dict[str, Any]:
        """Register an active webhook endpoint, generating a signing secret if omitted."""
        validated_url = _validate_webhook_url(url)
        normalized_types = _normalize_event_types(event_types)

        if signing_secret is None:
            resolved_secret = secrets.token_urlsafe(32)
        else:
            resolved_secret = signing_secret.strip()
            if not resolved_secret:
                raise ValidationDomainError("signing_secret must not be empty.")

        now = datetime.now(timezone.utc)
        endpoint = WebhookEndpointModel(
            id=str(uuid.uuid4()),
            url=validated_url,
            signing_secret=resolved_secret,
            event_types_json=json.dumps(normalized_types),
            is_active=True,
            created_at=now,
        )
        session.add(endpoint)
        await session.flush()

        return {
            "id": endpoint.id,
            "url": endpoint.url,
            "event_types": normalized_types,
            "is_active": endpoint.is_active,
            "created_at": normalize_occurred_at(now),
            "signing_secret": endpoint.signing_secret,
        }

    async def list_endpoints(self, session: AsyncSession) -> list[dict[str, Any]]:
        """List registered webhook endpoints without exposing signing secrets."""
        stmt = select(WebhookEndpointModel).order_by(
            WebhookEndpointModel.created_at.asc(),
            WebhookEndpointModel.id.asc(),
        )
        rows = (await session.execute(stmt)).scalars().all()
        return [
            {
                "id": row.id,
                "url": row.url,
                "event_types": json.loads(row.event_types_json),
                "is_active": row.is_active,
                "created_at": normalize_occurred_at(row.created_at),
            }
            for row in rows
        ]

    async def dispatch_pending(
        self,
        session: AsyncSession,
        http_client: httpx.AsyncClient,
        *,
        limit: int = 50,
        max_attempts: int = 5,
    ) -> dict[str, int]:
        """Deliver pending outbox messages with HMAC-SHA256 signatures."""
        stmt = (
            select(WebhookOutboxModel, WebhookEndpointModel)
            .join(
                WebhookEndpointModel,
                WebhookOutboxModel.endpoint_id == WebhookEndpointModel.id,
            )
            .where(WebhookOutboxModel.status == "pending")
            .order_by(WebhookOutboxModel.created_at.asc(), WebhookOutboxModel.id.asc())
            .limit(limit)
        )
        pairs = (await session.execute(stmt)).all()

        attempted = 0
        delivered = 0
        failed = 0

        for outbox, endpoint in pairs:
            attempted += 1
            body_bytes = outbox.payload_json.encode("utf-8")
            headers = build_signed_webhook_headers(endpoint.signing_secret, body_bytes)
            outbox.attempts += 1

            try:
                response = await http_client.post(
                    endpoint.url,
                    content=body_bytes,
                    headers=headers,
                )
            except httpx.HTTPError as exc:
                outbox.last_error = str(exc)[:500]
                if outbox.attempts >= max_attempts:
                    outbox.status = "failed"
                failed += 1
                continue

            if 200 <= response.status_code < 300:
                outbox.status = "delivered"
                outbox.delivered_at = datetime.now(timezone.utc)
                outbox.last_error = None
                delivered += 1
            else:
                outbox.last_error = f"HTTP {response.status_code}"
                if outbox.attempts >= max_attempts:
                    outbox.status = "failed"
                failed += 1

        await session.flush()
        return {"attempted": attempted, "delivered": delivered, "failed": failed}

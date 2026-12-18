"""Pure domain logic for hash-chained audit logs and signed webhook headers."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

GENESIS_HASH = "0" * 64


@dataclass(frozen=True, slots=True)
class AuditEventRecord:
    """Immutable domain representation of a hash-chained security audit event."""

    seq: int
    event_type: str
    actor_id: str | None
    subject_id: str | None
    metadata: dict[str, Any]
    occurred_at: datetime
    prev_hash: str
    event_hash: str


@dataclass(frozen=True, slots=True)
class ChainVerificationResult:
    """Outcome of verifying sequential hash-chain integrity across audit events."""

    valid: bool
    checked_count: int
    broken_seq: int | None = None
    reason: str | None = None


def ensure_utc_datetime(value: datetime) -> datetime:
    """Normalize naive or offset-aware datetimes to timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def normalize_occurred_at(occurred_at: datetime) -> str:
    """Render a datetime deterministically as UTC ISO-8601 with 'Z' suffix.

    Naive datetimes (e.g. returned by SQLite round-trips) are treated as UTC
    with microsecond precision so persisted records hash identically across DBs.
    """
    utc_dt = ensure_utc_datetime(occurred_at)
    return utc_dt.isoformat(timespec="microseconds").replace("+00:00", "Z")


def compute_event_hash(
    prev_hash: str,
    seq: int,
    event_type: str,
    actor_id: str | None,
    subject_id: str | None,
    metadata: dict[str, Any],
    occurred_at: datetime,
) -> str:
    """Compute the deterministic SHA-256 canonical JSON digest for an audit event."""
    payload = {
        "prev_hash": prev_hash,
        "seq": seq,
        "event_type": event_type,
        "actor_id": actor_id,
        "subject_id": subject_id,
        "metadata": metadata,
        "occurred_at": normalize_occurred_at(occurred_at),
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_hash_chain(events: Sequence[AuditEventRecord]) -> ChainVerificationResult:
    """Verify monotonic 1..N sequence numbers, prev_hash links, and SHA-256 digests."""
    if not events:
        return ChainVerificationResult(valid=True, checked_count=0)

    expected_prev_hash = GENESIS_HASH
    for idx, event in enumerate(events):
        expected_seq = idx + 1
        checked = idx + 1
        if event.seq != expected_seq:
            return ChainVerificationResult(
                valid=False,
                checked_count=checked,
                broken_seq=event.seq,
                reason=f"Sequence gap or ordering mismatch: expected {expected_seq}, got {event.seq}.",
            )
        if not hmac.compare_digest(event.prev_hash, expected_prev_hash):
            return ChainVerificationResult(
                valid=False,
                checked_count=checked,
                broken_seq=event.seq,
                reason=f"Previous hash linkage mismatch at seq {event.seq}.",
            )
        expected_hash = compute_event_hash(
            prev_hash=event.prev_hash,
            seq=event.seq,
            event_type=event.event_type,
            actor_id=event.actor_id,
            subject_id=event.subject_id,
            metadata=event.metadata,
            occurred_at=event.occurred_at,
        )
        if not hmac.compare_digest(event.event_hash, expected_hash):
            return ChainVerificationResult(
                valid=False,
                checked_count=checked,
                broken_seq=event.seq,
                reason=f"Event digest mismatch at seq {event.seq}.",
            )
        expected_prev_hash = event.event_hash

    return ChainVerificationResult(valid=True, checked_count=len(events))


def build_signed_webhook_headers(
    secret: str,
    body_bytes: bytes,
    timestamp: int | None = None,
) -> dict[str, str]:
    """Build JSON content-type and HMAC-SHA256 X-Identity-Signature headers."""
    if not isinstance(secret, str) or not secret:
        raise ValueError("Webhook signing secret must not be empty.")
    ts = int(time.time()) if timestamp is None else int(timestamp)
    signed_payload = f"{ts}.".encode("utf-8") + body_bytes
    signature = hmac.new(
        secret.encode("utf-8"),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Identity-Signature": f"t={ts},v1={signature}",
    }

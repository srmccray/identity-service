"""Pure helpers for single-use hashed workspace invitation tokens."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from core.errors import BadRequestError


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g. SQLite round-trips) to UTC-aware."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def generate_invitation_token() -> tuple[str, str]:
    """Return (raw_token, sha256_hex_digest) for a single-use workspace invitation."""
    raw = f"wsinv_{secrets.token_urlsafe(32)}"
    return raw, hash_invitation_token(raw)


def hash_invitation_token(raw_token: str) -> str:
    """Return the lowercase SHA-256 hex digest of an invitation token."""
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def validate_invitation_acceptance(
    *,
    invited_email: str,
    accepting_email: str,
    expires_at: datetime,
    accepted_at: datetime | None,
    revoked_at: datetime | None,
    now: datetime | None = None,
) -> None:
    """Validate that a workspace invitation is active, unexpired, and matches caller email."""
    current = ensure_utc(now) if now is not None else datetime.now(timezone.utc)
    if accepted_at is not None:
        raise BadRequestError("Invitation token has already been used.")
    if revoked_at is not None:
        raise BadRequestError("Invitation token has been revoked.")
    if ensure_utc(expires_at) <= current:
        raise BadRequestError("Invitation token has expired.")
    if invited_email.strip().lower() != accepting_email.strip().lower():
        raise BadRequestError("Invitation email does not match the signed-in account.")

"""HMAC-SHA256 signing and constant-time verification for lifecycle webhooks."""

from __future__ import annotations

import hashlib
import hmac
import json
import time

from pydantic import ValidationError

from identity_client.models import LifecycleWebhookEvent, WebhookVerificationError

_HEX_CHARS = frozenset("0123456789abcdefABCDEF")


def _compute_hmac_hex(secret: str, timestamp: int, body_bytes: bytes) -> str:
    signed_payload = f"{timestamp}.".encode("utf-8") + body_bytes
    return hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()


def _parse_signature_header(signature_header: str) -> tuple[int, list[str]]:
    if not isinstance(signature_header, str) or not signature_header.strip():
        raise WebhookVerificationError("Missing or empty signature header")

    timestamp: int | None = None
    v1_signatures: list[str] = []

    for raw_part in signature_header.split(","):
        part = raw_part.strip()
        if "=" not in part:
            raise WebhookVerificationError("Malformed signature header segment")
        key, _, value = part.partition("=")
        key = key.strip()
        value = value.strip()
        if key == "t":
            if timestamp is not None or not value.isdigit():
                raise WebhookVerificationError("Invalid webhook timestamp in signature header")
            timestamp = int(value)
        elif key == "v1":
            if not value or not all(ch in _HEX_CHARS for ch in value):
                raise WebhookVerificationError("Invalid v1 signature format")
            v1_signatures.append(value.lower())

    if timestamp is None or not v1_signatures:
        raise WebhookVerificationError("Signature header must contain 't' and 'v1' fields")

    return timestamp, v1_signatures


def sign_webhook_payload(
    secret: str,
    body_bytes: bytes,
    timestamp: int | None = None,
) -> str:
    """Create an `X-Identity-Signature` header value (`t=<unix>,v1=<hex>`)."""
    if not isinstance(secret, str) or not secret:
        raise ValueError("Webhook signing secret must not be empty")
    ts = int(time.time()) if timestamp is None else int(timestamp)
    digest = _compute_hmac_hex(secret, ts, body_bytes)
    return f"t={ts},v1={digest}"


def verify_webhook_signature(
    secret: str,
    body_bytes: bytes,
    signature_header: str,
    tolerance_seconds: int = 300,
    now: int | None = None,
) -> LifecycleWebhookEvent:
    """Verify webhook HMAC-SHA256 signature and replay window, returning LifecycleWebhookEvent."""
    if not isinstance(secret, str) or not secret:
        raise WebhookVerificationError("Webhook verification secret must not be empty")
    if tolerance_seconds < 0:
        raise WebhookVerificationError("tolerance_seconds must be non-negative")

    timestamp, v1_signatures = _parse_signature_header(signature_header)
    current_time = int(time.time()) if now is None else int(now)

    if abs(current_time - timestamp) > tolerance_seconds:
        raise WebhookVerificationError("Webhook timestamp is outside the replay tolerance window")

    expected = _compute_hmac_hex(secret, timestamp, body_bytes)
    matched = False
    for candidate in v1_signatures:
        if hmac.compare_digest(expected, candidate):
            matched = True
    if not matched:
        raise WebhookVerificationError("Webhook signature verification failed")

    try:
        payload = json.loads(body_bytes.decode("utf-8"))
        return LifecycleWebhookEvent.model_validate(payload)
    except (UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
        raise WebhookVerificationError(f"Invalid webhook JSON payload: {exc}") from exc

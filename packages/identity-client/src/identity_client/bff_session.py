"""Pure session, PKCE, signed-state, CSRF, and owner-allowlist helpers for Cookie BFFs."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from collections.abc import Iterable

DEFAULT_STATE_TTL_SECONDS = 300
DEFAULT_CSRF_COOKIE_NAME = "csrf_token"
DEFAULT_CSRF_HEADER_NAME = "X-CSRF-Token"


def b64url_encode(data: bytes) -> str:
    """Encode bytes using unpadded URL-safe base64."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(segment: str) -> bytes:
    """Decode unpadded URL-safe base64 text into bytes."""
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def generate_pkce_pair(verifier: str | None = None) -> tuple[str, str]:
    """Generate an RFC 7636 S256 ``(code_verifier, code_challenge)`` pair."""
    raw = verifier if verifier is not None else secrets.token_urlsafe(48)
    challenge = b64url_encode(hashlib.sha256(raw.encode("ascii")).digest())
    return raw, challenge


def sanitize_return_to(raw: str | None) -> str:
    """Allow only single-slash relative paths without control characters; else ``/``."""
    cleaned = (raw or "").strip()
    if not cleaned.startswith("/") or cleaned.startswith(("//", "/\\")):
        return "/"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return "/"
    return cleaned


def _sign_state(key: str, encoded: str) -> str:
    if not key.strip():
        raise ValueError("state_signing_key must not be empty")
    return b64url_encode(hmac.new(key.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest())


def encode_signed_state(
    key: str,
    *,
    state: str,
    code_verifier: str,
    return_to: str,
    now_ts: int,
    ttl_seconds: int = DEFAULT_STATE_TTL_SECONDS,
) -> str:
    """Create an HMAC-SHA256 signed OIDC state cookie value."""
    payload = {
        "state": state,
        "code_verifier": code_verifier,
        "return_to": sanitize_return_to(return_to),
        "exp": int(now_ts) + int(ttl_seconds),
    }
    encoded = b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return f"{encoded}.{_sign_state(key, encoded)}"


def decode_signed_state(key: str, token: str, *, now_ts: int) -> dict[str, str]:
    """Verify signature and expiry of a signed state token; raise ``ValueError`` on failure."""
    encoded, dot, signature = token.partition(".")
    if not dot or not signature or "." in signature:
        raise ValueError("malformed state token")
    if not hmac.compare_digest(signature, _sign_state(key, encoded)):
        raise ValueError("invalid state token signature")
    try:
        data = json.loads(b64url_decode(encoded))
        if not isinstance(data, dict):
            raise ValueError("state payload must be a JSON object")
        raw_exp = data["exp"]
        if isinstance(raw_exp, bool) or not isinstance(raw_exp, int):
            raise ValueError("invalid state exp")
        values = {name: str(data[name]) for name in ("state", "code_verifier", "return_to")}
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise ValueError("corrupt state token payload") from exc
    if raw_exp < now_ts:
        raise ValueError("expired state token")
    return {**values, "return_to": sanitize_return_to(values["return_to"])}


def csrf_matches(cookie: str | None, header: str | None) -> bool:
    """Constant-time comparison for double-submit CSRF cookie and header."""
    return bool(cookie) and bool(header) and hmac.compare_digest(str(cookie), str(header))


def parse_owner_emails(raw: str | Iterable[str]) -> frozenset[str]:
    """Normalize a comma-separated string or iterable of owner emails."""
    items = raw.split(",") if isinstance(raw, str) else raw
    return frozenset(part.strip().lower() for part in items if str(part).strip())


def is_owner_email(email: str | None, owners: frozenset[str]) -> bool:
    """Exact case-insensitive allowlist check; an empty allowlist admits nobody."""
    return bool(email) and str(email).strip().lower() in owners


__all__ = [
    "DEFAULT_CSRF_COOKIE_NAME",
    "DEFAULT_CSRF_HEADER_NAME",
    "DEFAULT_STATE_TTL_SECONDS",
    "b64url_decode",
    "b64url_encode",
    "csrf_matches",
    "decode_signed_state",
    "encode_signed_state",
    "generate_pkce_pair",
    "is_owner_email",
    "parse_owner_emails",
    "sanitize_return_to",
]

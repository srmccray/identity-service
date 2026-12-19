"""Pure WebAuthn Passkey helpers (RP ID, base64url, monotonic sign_count guard)."""

from __future__ import annotations

import base64
from urllib.parse import urlsplit

from core.errors import UnauthorizedError


def resolve_rp_id(issuer: str) -> str:
    """Derive the WebAuthn Relying Party ID hostname from the configured issuer URL."""
    parsed = urlsplit(issuer)
    return parsed.hostname or "localhost"


def resolve_expected_origin(issuer: str) -> str:
    """Normalize issuer to scheme://netloc origin for WebAuthn verification."""
    parsed = urlsplit(issuer)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return issuer.rstrip("/")


def b64url_encode(data: bytes) -> str:
    """Encode raw bytes to unpadded base64url ASCII string."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(value: str) -> bytes:
    """Decode an unpadded base64url string into raw bytes."""
    padded = value + "=" * ((4 - len(value) % 4) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def validate_sign_count(stored_count: int, new_count: int) -> bool:
    """Return True iff sign_count advances monotonically when authenticator tracks counters."""
    if new_count < 0:
        return False
    if stored_count == 0 and new_count == 0:
        return True
    return new_count > stored_count


def ensure_monotonic_sign_count(stored_count: int, new_count: int) -> None:
    """Raise UnauthorizedError on sign_count regression indicating a cloned credential."""
    if not validate_sign_count(stored_count, new_count):
        raise UnauthorizedError("Passkey signature counter regression detected.")

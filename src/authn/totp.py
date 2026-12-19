"""Pure Python stdlib RFC 6238 TOTP generator, verifier, and recovery code helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

DEFAULT_PERIOD_SECONDS = 30
DEFAULT_DIGITS = 6


def generate_totp_secret() -> str:
    """Generate a random 160-bit base32 TOTP secret without padding."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def build_otpauth_uri(*, secret_b32: str, account_email: str, issuer: str = "auth.stephenmccray.com") -> str:
    """Format a standard otpauth://totp/... provisioning URI."""
    label = quote(f"{issuer}:{account_email}")
    return f"otpauth://totp/{label}?secret={secret_b32}&issuer={quote(issuer)}&digits={DEFAULT_DIGITS}&period={DEFAULT_PERIOD_SECONDS}"


def compute_totp_code(secret_b32: str, time_step: int, *, digits: int = DEFAULT_DIGITS) -> str:
    """Compute an RFC 6238 HMAC-SHA1 OTP code for the given secret and integer time step."""
    padded = secret_b32.strip().upper().replace(" ", "")
    padded += "=" * ((8 - len(padded) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    counter = struct.pack(">Q", int(time_step))
    digest = hmac.new(key, counter, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return str(code_int).zfill(digits)


def verify_totp_code(
    *,
    secret_b32: str,
    code: str,
    now_timestamp: float | None = None,
    last_used_step: int | None = None,
    skew_windows: int = 1,
    period_seconds: int = DEFAULT_PERIOD_SECONDS,
) -> int | None:
    """Return matched time_step iff code is valid within skew and strictly newer than last_used_step."""
    cleaned = code.strip().replace(" ", "")
    if len(cleaned) != DEFAULT_DIGITS or not cleaned.isdigit():
        return None
    ts = time.time() if now_timestamp is None else now_timestamp
    current_step = int(ts // period_seconds)
    for delta in range(-skew_windows, skew_windows + 1):
        candidate_step = current_step + delta
        if candidate_step < 0:
            continue
        if last_used_step is not None and candidate_step <= last_used_step:
            continue
        expected = compute_totp_code(secret_b32, candidate_step)
        if hmac.compare_digest(expected, cleaned):
            return candidate_step
    return None


def generate_recovery_codes(count: int = 8) -> list[str]:
    """Generate human-friendly single-use MFA recovery codes."""
    codes: list[str] = []
    for _ in range(count):
        raw = secrets.token_hex(5).upper()
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes


def hash_recovery_code(code: str) -> str:
    """Normalize and SHA-256 hash a recovery code for storage."""
    normalized = code.strip().upper().replace("-", "").replace(" ", "")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

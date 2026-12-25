"""Edge-verifiable HS256 site-session cookie and key-ring helpers for platform-cdk viewerGate."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

DEFAULT_SITE_COOKIE_NAME = "site_session"
DEFAULT_SITE_TTL_SECONDS = 12 * 60 * 60
SITE_KEYS_PARAMETER_NAME = "SITE_SESSION_KEYS"
RELOAD_TTL_SECONDS = 300.0
KID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
KID_TIME_FORMAT = "%Y%m%d%H%M"

KeyRingSource = Callable[[], "SiteKeyRing"]


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def _json_segment(value: dict[str, object]) -> str:
    return _b64url_encode(json.dumps(value, separators=(",", ":")).encode("utf-8"))


def _hmac_signature(secret: str, signing_input: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256)
    return _b64url_encode(digest.digest())


def new_site_kid(now: datetime | None = None) -> str:
    """Return a timestamped ``YYYYMMDDHHMM-<hex>`` key ID for rotation/retirement."""
    ts = (now or datetime.now(UTC)).astimezone(UTC)
    return f"{ts.strftime(KID_TIME_FORMAT)}-{secrets.token_hex(3)}"


def new_site_secret() -> str:
    """Generate a URL-safe printable HMAC secret compatible with CloudFront KeyValueStore."""
    return secrets.token_urlsafe(32)


def kid_created_at(kid: str) -> datetime | None:
    """Parse creation timestamp from ``YYYYMMDDHHMM-<hex>`` key IDs, or ``None``."""
    stamp, dash, _ = kid.partition("-")
    if not dash:
        return None
    try:
        return datetime.strptime(stamp, KID_TIME_FORMAT).replace(tzinfo=UTC)
    except ValueError:
        return None


def _created_before(kid: str, cutoff: datetime) -> bool:
    created = kid_created_at(kid)
    return created is None or created <= cutoff


@dataclass(frozen=True)
class SiteKeyRing:
    """``kid`` -> HMAC secret mapping plus ``active`` kid; secrets are excluded from ``repr``."""

    active: str
    keys: dict[str, str] = field(repr=False)

    def __post_init__(self) -> None:
        if not self.keys:
            raise ValueError("site key ring has no keys")
        for kid, secret in self.keys.items():
            if not KID_PATTERN.match(kid):
                raise ValueError(f"invalid site key id {kid!r}")
            if not secret:
                raise ValueError(f"site key {kid!r} is empty")
        if self.active not in self.keys:
            raise ValueError(f"active site key {self.active!r} is not in the ring")

    @classmethod
    def parse(cls, raw: str) -> SiteKeyRing:
        """Parse ``{"active": kid, "keys": {kid: secret}}`` JSON; raise ``ValueError`` if invalid."""
        try:
            data = json.loads(raw)
            active, keys = data["active"], data["keys"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError("SITE_SESSION_KEYS is not a valid key ring") from exc
        if not isinstance(active, str) or not isinstance(keys, dict):
            raise ValueError("SITE_SESSION_KEYS is not a valid key ring")
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in keys.items()):
            raise ValueError("SITE_SESSION_KEYS is not a valid key ring")
        return cls(active=active, keys=dict(keys))

    def dump(self) -> str:
        """Serialize the key ring to deterministic JSON."""
        return json.dumps({"active": self.active, "keys": self.keys}, sort_keys=True)

    @classmethod
    def generate(cls, now: datetime | None = None) -> SiteKeyRing:
        """Create a fresh single-key ring."""
        kid = new_site_kid(now)
        return cls(active=kid, keys={kid: new_site_secret()})

    def rotated(self, now: datetime | None = None) -> SiteKeyRing:
        """Return a new ring with a fresh active ``kid`` while retaining existing keys."""
        kid = new_site_kid(now)
        return SiteKeyRing(active=kid, keys={**self.keys, kid: new_site_secret()})

    def retired(self, now: datetime, older_than: timedelta) -> SiteKeyRing:
        """Drop inactive keys created at or before ``now - older_than``."""
        cutoff = now - older_than
        keep = {
            kid: secret
            for kid, secret in self.keys.items()
            if kid == self.active or not _created_before(kid, cutoff)
        }
        return SiteKeyRing(active=self.active, keys=keep)


def mint_site_token(
    ring: SiteKeyRing,
    now_ts: int,
    ttl_seconds: int = DEFAULT_SITE_TTL_SECONDS,
) -> str:
    """Mint a compact HS256 JWS containing only ``{v, iat, exp}`` (no identity claims)."""
    header = _json_segment({"alg": "HS256", "kid": ring.active})
    payload = _json_segment({"v": 1, "iat": int(now_ts), "exp": int(now_ts) + int(ttl_seconds)})
    signing_input = f"{header}.{payload}"
    return f"{signing_input}.{_hmac_signature(ring.keys[ring.active], signing_input)}"


def verify_site_token(token: str, ring: SiteKeyRing, now_ts: float) -> bool:
    """Verify shape, HS256 alg, known kid, non-expired exp, and HMAC signature."""
    parts = token.split(".")
    if len(parts) != 3:
        return False
    try:
        header = json.loads(_b64url_decode(parts[0]))
        payload = json.loads(_b64url_decode(parts[1]))
    except (ValueError, UnicodeDecodeError):
        return False
    if not isinstance(header, dict) or header.get("alg") != "HS256":
        return False
    kid = header.get("kid")
    if not isinstance(kid, str) or kid not in ring.keys:
        return False
    exp = payload.get("exp") if isinstance(payload, dict) else None
    if isinstance(exp, bool) or not isinstance(exp, (int, float)) or exp <= now_ts:
        return False
    expected = _hmac_signature(ring.keys[kid], f"{parts[0]}.{parts[1]}")
    return hmac.compare_digest(expected, parts[2])


class ReloadingKeyRing:
    """Return a cached ``SiteKeyRing``, reloading after ``ttl_seconds`` while keeping last good."""

    def __init__(
        self,
        initial: SiteKeyRing,
        load: Callable[[], str],
        clock: Callable[[], float] = time.monotonic,
        ttl_seconds: float = RELOAD_TTL_SECONDS,
    ) -> None:
        self._ring = initial
        self._load = load
        self._clock = clock
        self._ttl_seconds = ttl_seconds
        self._loaded_at = clock()

    def __call__(self) -> SiteKeyRing:
        now = self._clock()
        if now - self._loaded_at >= self._ttl_seconds:
            self._loaded_at = now
            with contextlib.suppress(Exception):
                self._ring = SiteKeyRing.parse(self._load())
        return self._ring


__all__ = [
    "DEFAULT_SITE_COOKIE_NAME",
    "DEFAULT_SITE_TTL_SECONDS",
    "KID_PATTERN",
    "RELOAD_TTL_SECONDS",
    "SITE_KEYS_PARAMETER_NAME",
    "KeyRingSource",
    "ReloadingKeyRing",
    "SiteKeyRing",
    "kid_created_at",
    "mint_site_token",
    "new_site_kid",
    "new_site_secret",
    "verify_site_token",
]

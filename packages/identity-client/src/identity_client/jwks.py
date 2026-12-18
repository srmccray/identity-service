"""Cached asynchronous JWKS client supporting Ed25519 (OKP) keys and single-flight rotation."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx
import jwt

from identity_client.models import IdentityClientConfig, TokenVerificationError


class JWKSClient:
    """Fetches, converts, and caches Ed25519 JWKS public keys by key ID (kid)."""

    def __init__(
        self,
        config: IdentityClientConfig,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 5.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._config = config
        self._transport = transport
        self._timeout = timeout
        self._clock = clock or time.monotonic
        self._lock = asyncio.Lock()
        self._keys: dict[str, Any] = {}
        self._expires_at: float = 0.0
        self._last_forced_refresh: float | None = None

    def seed_jwks(self, jwks_dict: Mapping[str, Any]) -> None:
        """Populate the local key cache directly from a JWKS dictionary for offline usage."""
        parsed = self._parse_jwks(jwks_dict)
        self._keys = parsed
        self._expires_at = self._clock() + self._config.cache_ttl_seconds
        self._last_forced_refresh = None

    async def get_signing_key(self, kid: str) -> Any:
        """Return the Ed25519 public key for `kid`, refreshing JWKS with single-flight protection."""
        if not kid or not isinstance(kid, str):
            raise TokenVerificationError("Missing or invalid 'kid'")

        now = self._clock()
        if now < self._expires_at and kid in self._keys:
            return self._keys[kid]

        async with self._lock:
            now = self._clock()
            if now < self._expires_at and kid in self._keys:
                return self._keys[kid]

            cache_expired = now >= self._expires_at or not self._keys
            if not cache_expired and self._on_cooldown(now):
                raise TokenVerificationError(
                    f"Signing key {kid!r} not found and JWKS refresh is on cooldown"
                )

            if not cache_expired:
                self._last_forced_refresh = now
            else:
                self._last_forced_refresh = None

            self._keys = await self._fetch_jwks()
            self._expires_at = self._clock() + self._config.cache_ttl_seconds

            if kid in self._keys:
                return self._keys[kid]

        raise TokenVerificationError(f"Signing key {kid!r} not found in JWKS")

    def _on_cooldown(self, now: float) -> bool:
        if self._last_forced_refresh is None:
            return False
        return (now - self._last_forced_refresh) < self._config.refresh_cooldown_seconds

    async def _fetch_jwks(self) -> dict[str, Any]:
        jwks_url = self._config.jwks_url
        if not jwks_url:
            raise TokenVerificationError("JWKS URL is not configured")
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=self._timeout,
            ) as client:
                response = await client.get(jwks_url)
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TokenVerificationError(f"Failed to fetch JWKS from {jwks_url}: {exc}") from exc

        if not isinstance(payload, Mapping):
            raise TokenVerificationError("Invalid JWKS response: expected JSON object")
        return self._parse_jwks(payload)

    @staticmethod
    def _parse_jwks(jwks_dict: Mapping[str, Any]) -> dict[str, Any]:
        raw_keys = jwks_dict.get("keys")
        if not isinstance(raw_keys, list):
            raise TokenVerificationError("Invalid JWKS payload: missing 'keys' list")

        parsed: dict[str, Any] = {}
        for entry in raw_keys:
            if not isinstance(entry, Mapping):
                continue
            kid = entry.get("kid")
            if not isinstance(kid, str) or not kid.strip():
                continue
            if entry.get("kty") != "OKP" or entry.get("crv") != "Ed25519":
                continue
            use = entry.get("use")
            if use is not None and use != "sig":
                continue
            alg = entry.get("alg")
            if alg is not None and alg != "EdDSA":
                continue
            try:
                parsed[kid] = jwt.algorithms.OKPAlgorithm.from_jwk(dict(entry))
            except Exception as exc:
                raise TokenVerificationError(f"Invalid Ed25519 JWK for kid {kid!r}: {exc}") from exc
        return parsed

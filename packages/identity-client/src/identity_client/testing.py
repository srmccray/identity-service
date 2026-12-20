"""Offline testing kit for downstream FastAPI/Python apps using identity-client."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from identity_client.jwks import JWKSClient
from identity_client.models import IdentityClientConfig
from identity_client.verifier import JWTVerifier
from identity_client.webhooks import sign_webhook_payload

_DEFAULT_ISSUER = "http://identity.local.test"
_DEFAULT_AUDIENCE = "test-client"


def _public_jwk(kid: str, private_key: Ed25519PrivateKey) -> dict[str, Any]:
    raw_jwk = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(private_key.public_key()))
    raw_jwk.pop("d", None)
    return {
        "kty": "OKP",
        "crv": "Ed25519",
        "x": str(raw_jwk["x"]),
        "kid": kid,
        "use": "sig",
        "alg": "EdDSA",
    }


class LocalIssuer:
    """In-memory Ed25519 OIDC issuer and offline JWKS stub for unit/integration tests."""

    def __init__(
        self,
        *,
        issuer: str = _DEFAULT_ISSUER,
        audience: str = _DEFAULT_AUDIENCE,
        kid: str | None = None,
    ) -> None:
        self._issuer = issuer.rstrip("/")
        self._audience = audience
        initial_kid = kid or f"test-kid-{uuid.uuid4().hex[:8]}"
        self._active_kid = initial_kid
        self._keys: dict[str, Ed25519PrivateKey] = {
            initial_kid: Ed25519PrivateKey.generate()
        }

    @property
    def issuer(self) -> str:
        """Return the configured issuer URL."""
        return self._issuer

    @property
    def audience(self) -> str:
        """Return the default audience/client_id."""
        return self._audience

    @property
    def active_kid(self) -> str:
        """Return the currently active signing key ID."""
        return self._active_kid

    def rotate_key(self, new_kid: str | None = None) -> str:
        """Activate a new signing key while retaining prior keys in JWKS."""
        resolved_kid = new_kid or f"test-kid-{uuid.uuid4().hex[:8]}"
        if resolved_kid in self._keys:
            raise ValueError(f"Key ID {resolved_kid!r} already exists.")
        self._keys[resolved_kid] = Ed25519PrivateKey.generate()
        self._active_kid = resolved_kid
        return resolved_kid

    def jwks(self) -> dict[str, Any]:
        """Return an RFC 8037 OKP JWKS dictionary for active and retiring keys."""
        ordered = [self._active_kid, *(k for k in self._keys if k != self._active_kid)]
        return {"keys": [_public_jwk(kid, self._keys[kid]) for kid in ordered]}

    def mock_transport(self) -> httpx.MockTransport:
        """Return an httpx.MockTransport serving JWKS offline and blocking network calls."""

        def _handle(request: httpx.Request) -> httpx.Response:
            if request.method == "GET" and request.url.path == "/.well-known/jwks.json":
                return httpx.Response(200, json=self.jwks())
            raise httpx.ConnectError(
                f"Offline LocalIssuer blocked external request to {request.url}",
                request=request,
            )

        return httpx.MockTransport(_handle)

    def config(
        self,
        *,
        audience: str | None = None,
        cache_ttl_seconds: int = 300,
        refresh_cooldown_seconds: int = 0,
    ) -> IdentityClientConfig:
        """Build an IdentityClientConfig matching this LocalIssuer."""
        return IdentityClientConfig(
            issuer=self._issuer,
            audience=audience or self._audience,
            jwks_url=f"{self._issuer}/.well-known/jwks.json",
            cache_ttl_seconds=cache_ttl_seconds,
            refresh_cooldown_seconds=refresh_cooldown_seconds,
        )

    def jwks_client(self, config: IdentityClientConfig | None = None) -> JWKSClient:
        """Return a JWKSClient pre-seeded with this issuer's keys and offline transport."""
        resolved_cfg = config if config is not None else self.config()
        client = JWKSClient(resolved_cfg, transport=self.mock_transport())
        client.seed_jwks(self.jwks())
        return client

    def verifier(
        self,
        *,
        audience: str | None = None,
        leeway_seconds: int = 0,
    ) -> JWTVerifier:
        """Return a JWTVerifier bound to this LocalIssuer with zero network access."""
        cfg = self.config(audience=audience)
        return JWTVerifier(
            cfg,
            jwks_client=self.jwks_client(cfg),
            leeway_seconds=leeway_seconds,
        )

    def mint_token(
        self,
        *,
        sub: str = "user-test-1",
        aud: str | list[str] | None = None,
        email: str | None = "dev@example.test",
        roles: Sequence[str] = (),
        scopes: Sequence[str] = ("openid", "profile", "email"),
        amr: Sequence[str] = ("pwd",),
        ws_id: str | None = None,
        ws_role: str | None = None,
        perms: Sequence[str] = (),
        expires_in_seconds: int = 900,
        kid: str | None = None,
        jti: str | None = None,
        extra_claims: Mapping[str, Any] | None = None,
    ) -> str:
        """Mint an EdDSA-signed JWT with the specified principal claims."""
        signing_kid = kid or self._active_kid
        if signing_kid not in self._keys:
            raise ValueError(f"Unknown signing kid {signing_kid!r}")
        now = int(time.time())
        payload: dict[str, Any] = {
            "iss": self._issuer,
            "sub": sub,
            "aud": aud if aud is not None else self._audience,
            "iat": now,
            "exp": now + int(expires_in_seconds),
            "jti": jti or str(uuid.uuid4()),
            "roles": list(roles),
            "scope": " ".join(str(item) for item in scopes if item),
            "amr": list(amr),
        }
        if email is not None:
            payload["email"] = email
        if ws_id is not None:
            payload["workspace_id"] = ws_id
            payload["ws_id"] = ws_id
        if ws_role is not None:
            payload["ws_role"] = ws_role
        if perms:
            payload["perms"] = sorted({str(p).strip().lower() for p in perms if str(p).strip()})
        if extra_claims:
            payload.update(extra_claims)
        return jwt.encode(
            payload,
            self._keys[signing_kid],
            algorithm="EdDSA",
            headers={"kid": signing_kid},
        )


def create_test_issuer(
    *,
    issuer: str = _DEFAULT_ISSUER,
    audience: str = _DEFAULT_AUDIENCE,
    kid: str | None = None,
) -> LocalIssuer:
    """Create a fresh offline LocalIssuer instance for tests."""
    return LocalIssuer(issuer=issuer, audience=audience, kid=kid)


def sign_test_webhook(
    secret: str,
    event_type: str,
    data: Mapping[str, Any],
    *,
    event_id: str | None = None,
    timestamp: int | None = None,
) -> tuple[bytes, dict[str, str]]:
    """Build canonical webhook JSON bytes and signed X-Identity-Signature headers."""
    raw_body = json.dumps(
        {
            "event_id": event_id or f"evt-{uuid.uuid4().hex[:12]}",
            "event_type": event_type,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "data": dict(data),
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    signature = sign_webhook_payload(secret, raw_body, timestamp=timestamp)
    return raw_body, {
        "X-Identity-Signature": signature,
        "Content-Type": "application/json",
    }


__all__ = [
    "LocalIssuer",
    "create_test_issuer",
    "sign_test_webhook",
]

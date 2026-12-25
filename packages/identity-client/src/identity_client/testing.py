"""Offline testing kit for downstream FastAPI/Python apps using identity-client."""

from __future__ import annotations

import hashlib
import json
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import Request
from pydantic import BaseModel, Field

from identity_client.bff_session import b64url_encode
from identity_client.jwks import JWKSClient
from identity_client.models import IdentityClientConfig, Principal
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


class TestPrincipal(BaseModel):
    """Deterministic Principal builder for FastAPI dependency overrides."""

    __test__ = False

    sub: str = "user-test-1"
    email: str | None = "dev@example.test"
    aud: str | list[str] = _DEFAULT_AUDIENCE
    iss: str = _DEFAULT_ISSUER
    roles: list[str] = Field(default_factory=list)
    scopes: list[str] = Field(default_factory=lambda: ["openid", "profile", "email"])
    amr: list[str] = Field(default_factory=lambda: ["pwd"])
    ws_id: str | None = None
    ws_role: str | None = None
    perms: list[str] = Field(default_factory=list)
    jti: str | None = None
    exp: int = Field(default_factory=lambda: int(time.time()) + 900)

    def to_principal(self) -> Principal:
        return Principal(
            sub=self.sub,
            email=self.email,
            aud=self.aud,
            iss=self.iss,
            roles=list(self.roles),
            scopes=list(self.scopes),
            amr=list(self.amr),
            workspace_id=self.ws_id,
            ws_id=self.ws_id,
            ws_role=self.ws_role,
            perms=list(self.perms),
            jti=self.jti or str(uuid.uuid4()),
            exp=self.exp,
        )


def create_test_principal_dependency(
    principal: TestPrincipal | Principal,
) -> Callable[[Request], Awaitable[Principal]]:
    """Return a FastAPI dependency override returning ``principal`` with zero HTTP calls."""
    resolved = principal.to_principal() if isinstance(principal, TestPrincipal) else principal

    async def _override(request: Request) -> Principal:
        request.state.principal = resolved
        return resolved

    return _override


class LocalIssuer:
    """In-memory Ed25519 OIDC issuer, PKCE/refresh token endpoint, and offline JWKS stub."""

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
        self._auth_codes: dict[str, dict[str, Any]] = {}
        self._refresh_tokens: dict[str, dict[str, Any]] = {}
        self._revoked_families: set[str] = set()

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

    def issue_authorization_code(
        self,
        *,
        client_id: str | None = None,
        redirect_uri: str = "http://localhost/callback",
        code_challenge: str | None = None,
        sub: str = "user-test-1",
        email: str | None = "dev@example.test",
        roles: Sequence[str] = (),
        scopes: Sequence[str] = ("openid", "profile", "email", "offline_access"),
        amr: Sequence[str] = ("pwd",),
        ws_id: str | None = None,
        ws_role: str | None = None,
        perms: Sequence[str] = (),
        expires_in_seconds: int = 900,
        extra_claims: Mapping[str, Any] | None = None,
    ) -> str:
        """Create a single-use authorization code exchangeable at ``POST /oauth/token``."""
        code = f"code-{secrets.token_urlsafe(16)}"
        self._auth_codes[code] = {
            "client_id": client_id or self._audience,
            "redirect_uri": redirect_uri,
            "code_challenge": code_challenge,
            "claims": {
                "sub": sub,
                "aud": client_id or self._audience,
                "email": email,
                "roles": tuple(roles),
                "scopes": tuple(scopes),
                "amr": tuple(amr),
                "ws_id": ws_id,
                "ws_role": ws_role,
                "perms": tuple(perms),
                "expires_in_seconds": expires_in_seconds,
                "extra_claims": dict(extra_claims) if extra_claims else None,
            },
        }
        return code

    def _issue_refresh_token(self, family_id: str, client_id: str, claims: dict[str, Any]) -> str:
        token = f"rt-{secrets.token_urlsafe(24)}"
        self._refresh_tokens[token] = {
            "family_id": family_id,
            "client_id": client_id,
            "used": False,
            "claims": claims,
        }
        return token

    def _handle_token_request(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items() if v}
        grant_type = form.get("grant_type", "")
        if grant_type == "authorization_code":
            rec = self._auth_codes.pop(form.get("code", ""), None)
            if rec is None:
                return httpx.Response(400, json={"error": "invalid_grant"})
            if form.get("client_id") != rec["client_id"] or form.get("redirect_uri") != rec["redirect_uri"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            expected_challenge = rec["code_challenge"]
            if expected_challenge is not None:
                verifier = form.get("code_verifier", "")
                computed = b64url_encode(hashlib.sha256(verifier.encode("ascii")).digest())
                if not verifier or computed != expected_challenge:
                    return httpx.Response(400, json={"error": "invalid_grant"})
            claims = rec["claims"]
            access = self.mint_token(**claims)
            body: dict[str, Any] = {
                "access_token": access,
                "token_type": "Bearer",
                "expires_in": claims["expires_in_seconds"],
            }
            if "offline_access" in claims["scopes"]:
                body["refresh_token"] = self._issue_refresh_token(
                    uuid.uuid4().hex, rec["client_id"], claims
                )
            return httpx.Response(200, json=body)

        if grant_type == "refresh_token":
            rec = self._refresh_tokens.get(form.get("refresh_token", ""))
            if rec is None or form.get("client_id") != rec["client_id"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            family_id = rec["family_id"]
            if rec["used"] or family_id in self._revoked_families:
                self._revoked_families.add(family_id)
                return httpx.Response(400, json={"error": "invalid_grant"})
            rec["used"] = True
            claims = rec["claims"]
            return httpx.Response(
                200,
                json={
                    "access_token": self.mint_token(**claims),
                    "refresh_token": self._issue_refresh_token(family_id, rec["client_id"], claims),
                    "token_type": "Bearer",
                    "expires_in": claims["expires_in_seconds"],
                },
            )

        return httpx.Response(400, json={"error": "unsupported_grant_type"})

    def mock_transport(self) -> httpx.MockTransport:
        """Return an httpx.MockTransport serving JWKS & /oauth/token offline."""

        def _handle(request: httpx.Request) -> httpx.Response:
            if request.method == "GET" and request.url.path == "/.well-known/jwks.json":
                return httpx.Response(200, json=self.jwks())
            if request.method == "POST" and request.url.path == "/oauth/token":
                return self._handle_token_request(request)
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
    "TestPrincipal",
    "create_test_issuer",
    "create_test_principal_dependency",
    "sign_test_webhook",
]

"""Blackbox frontdoor tests for the identity-client FastAPI SDK (ADR-0003)."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    Principal,
    create_principal_dependency,
    require_roles,
    require_scopes,
    verify_webhook_signature,
)

ISSUER = "https://auth.example.test"
AUDIENCE = "movie-ranking-api"


def make_keypair(kid: str) -> tuple[Ed25519PrivateKey, dict[str, Any]]:
    private_key = Ed25519PrivateKey.generate()
    jwk = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(private_key.public_key()))
    jwk["kid"] = kid
    jwk["use"] = "sig"
    jwk["alg"] = "EdDSA"
    return private_key, jwk


def issue_token(
    private_key: Ed25519PrivateKey,
    kid: str,
    *,
    sub: str = "user-123",
    aud: str | list[str] = AUDIENCE,
    iss: str = ISSUER,
    exp_offset: int = 300,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": sub,
        "email": "priya@example.test",
        "aud": aud,
        "iss": iss,
        "exp": now + exp_offset,
        "roles": ["member"],
        "scopes": ["movies:read"],
        "amr": ["pwd"],
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, private_key, algorithm="EdDSA", headers={"kid": kid})


def build_app(verifier: JWTVerifier, *, cookie_name: str | None = None) -> FastAPI:
    app = FastAPI()
    current_principal = create_principal_dependency(verifier, cookie_name=cookie_name)

    @app.get("/me")
    async def read_me(principal: Principal = Depends(current_principal)) -> dict[str, Any]:
        return principal.model_dump()

    @app.post("/movies")
    async def create_movie(principal: Principal = Depends(current_principal)) -> dict[str, Any]:
        return {"created_by": principal.sub}

    @app.put("/movies/{movie_id}")
    async def update_movie(
        movie_id: str,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        return {"movie_id": movie_id, "updated_by": principal.sub}

    @app.patch("/movies/{movie_id}")
    async def patch_movie(
        movie_id: str,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        return {"movie_id": movie_id, "patched_by": principal.sub}

    @app.delete("/movies/{movie_id}")
    async def delete_movie(
        movie_id: str,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        return {"movie_id": movie_id, "deleted_by": principal.sub}

    @app.get("/scoped", dependencies=[Depends(current_principal)])
    async def scoped_route(
        principal: Principal = Depends(require_scopes("movies:read", "movies:write")),
    ) -> dict[str, Any]:
        return {"sub": principal.sub, "scopes": principal.scopes}

    @app.get("/admin")
    async def admin_route(
        principal: Principal = Depends(require_roles("platform:admin", principal_dep=current_principal)),
    ) -> dict[str, Any]:
        return {"sub": principal.sub, "roles": principal.roles}

    @app.post("/webhooks/identity")
    async def receive_webhook(request: Request) -> dict[str, str]:
        body = await request.body()
        sig = request.headers.get("X-Identity-Signature", "")
        event = verify_webhook_signature(request.app.state.webhook_secret, body, sig)
        return {"event_id": event.event_id, "event_type": event.event_type}

    return app


def test_config_default_jwks_url_strips_trailing_slash() -> None:
    cfg = IdentityClientConfig(issuer="https://auth.example.test/", audience=AUDIENCE)
    assert cfg.jwks_url == "https://auth.example.test/.well-known/jwks.json"


def test_offline_cached_jwks_verifies_without_http_requests() -> None:
    priv1, jwk1 = make_keypair("kid-1")
    request_count = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(200, json={"keys": [jwk1]})

    cfg = IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE)
    jwks = JWKSClient(cfg, transport=httpx.MockTransport(handler))
    jwks.seed_jwks({"keys": [jwk1]})
    app = build_app(JWTVerifier(cfg, jwks_client=jwks))
    client = TestClient(app)

    token = issue_token(
        priv1,
        "kid-1",
        extra_claims={"scope": "movies:read movies:write", "scopes": None, "workspace_id": "ws-9", "jti": "jti-1"},
    )
    for _ in range(5):
        resp = client.get("/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["sub"] == "user-123"
        assert body["email"] == "priya@example.test"
        assert body["scopes"] == ["movies:read", "movies:write"]
        assert body["workspace_id"] == "ws-9"
        assert body["jti"] == "jti-1"

    assert request_count == 0


async def test_key_rotation_single_flight_refresh_and_cooldown() -> None:
    priv1, jwk1 = make_keypair("kid-1")
    priv2, jwk2 = make_keypair("kid-2")
    priv3, _ = make_keypair("kid-3")

    active_keys: list[dict[str, Any]] = [jwk1]
    request_count = 0

    async def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        await asyncio.sleep(0.01)
        return httpx.Response(200, json={"keys": list(active_keys)})

    cfg = IdentityClientConfig(
        issuer=ISSUER,
        audience=AUDIENCE,
        cache_ttl_seconds=300,
        refresh_cooldown_seconds=5,
    )
    verifier = JWTVerifier(cfg, transport=httpx.MockTransport(handler))
    app = build_app(verifier)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        tok1 = issue_token(priv1, "kid-1")
        r1 = await client.get("/me", headers={"Authorization": f"Bearer {tok1}"})
        assert r1.status_code == 200
        assert request_count == 1

        # Rotate server to publish kid-1 + kid-2 and send 5 concurrent requests with kid-2
        active_keys.append(jwk2)
        tok2 = issue_token(priv2, "kid-2")
        responses = await asyncio.gather(
            *[client.get("/me", headers={"Authorization": f"Bearer {tok2}"}) for _ in range(5)]
        )
        assert all(resp.status_code == 200 for resp in responses)
        assert request_count == 2

        # Unknown kid-3 immediately after forced refresh is blocked by cooldown (0 extra HTTP calls)
        tok3 = issue_token(priv3, "kid-3")
        r3 = await client.get("/me", headers={"Authorization": f"Bearer {tok3}"})
        assert r3.status_code == 401
        assert r3.headers["www-authenticate"] == "Bearer"
        assert request_count == 2


def test_invalid_tokens_and_alg_confusion_return_401() -> None:
    priv1, jwk1 = make_keypair("kid-1")
    cfg = IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE)
    jwks = JWKSClient(cfg)
    jwks.seed_jwks({"keys": [jwk1]})
    client = TestClient(build_app(JWTVerifier(cfg, jwks_client=jwks)))

    expired = issue_token(priv1, "kid-1", exp_offset=-120)
    wrong_aud = issue_token(priv1, "kid-1", aud="other-service")
    wrong_iss = issue_token(priv1, "kid-1", iss="https://evil.example.test")
    hs256_token = jwt.encode(
        {"sub": "u1", "aud": AUDIENCE, "iss": ISSUER, "exp": int(time.time()) + 300},
        secrets.token_hex(32),
        algorithm="HS256",
        headers={"kid": "kid-1"},
    )
    none_token = jwt.encode(
        {"sub": "u1", "aud": AUDIENCE, "iss": ISSUER, "exp": int(time.time()) + 300},
        None,
        algorithm="none",
        headers={"kid": "kid-1"},
    )
    no_kid_token = jwt.encode(
        {"sub": "u1", "aud": AUDIENCE, "iss": ISSUER, "exp": int(time.time()) + 300},
        priv1,
        algorithm="EdDSA",
    )

    for bad_token in (expired, wrong_aud, wrong_iss, hs256_token, none_token, no_kid_token):
        resp = client.get("/me", headers={"Authorization": f"Bearer {bad_token}"})
        assert resp.status_code == 401
        assert resp.headers["www-authenticate"] == "Bearer"

    missing_auth = client.get("/me")
    assert missing_auth.status_code == 401
    assert missing_auth.headers["www-authenticate"] == "Bearer"

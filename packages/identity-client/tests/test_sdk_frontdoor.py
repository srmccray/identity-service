"""Blackbox frontdoor tests for the identity-client FastAPI SDK (ADR-0003)."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    LifecycleWebhookEvent,
    Principal,
    WebhookVerificationError,
    create_principal_dependency,
    require_roles,
    require_scopes,
    sign_webhook_payload,
    verify_webhook_signature,
)

ISSUER = "https://auth.example.test"
AUDIENCE = "movie-ranking-api"


def _make_keypair(kid: str) -> tuple[Ed25519PrivateKey, dict[str, Any]]:
    private_key = Ed25519PrivateKey.generate()
    jwk = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(private_key.public_key()))
    jwk["kid"] = kid
    jwk["use"] = "sig"
    jwk["alg"] = "EdDSA"
    return private_key, jwk


def _issue_token(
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


def _build_app(verifier: JWTVerifier, *, cookie_name: str | None = None) -> FastAPI:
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
    priv1, jwk1 = _make_keypair("kid-1")
    request_count = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(200, json={"keys": [jwk1]})

    cfg = IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE)
    jwks = JWKSClient(cfg, transport=httpx.MockTransport(handler))
    jwks.seed_jwks({"keys": [jwk1]})
    app = _build_app(JWTVerifier(cfg, jwks_client=jwks))
    client = TestClient(app)

    token = _issue_token(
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
    priv1, jwk1 = _make_keypair("kid-1")
    priv2, jwk2 = _make_keypair("kid-2")
    priv3, _ = _make_keypair("kid-3")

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
    app = _build_app(verifier)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        tok1 = _issue_token(priv1, "kid-1")
        r1 = await client.get("/me", headers={"Authorization": f"Bearer {tok1}"})
        assert r1.status_code == 200
        assert request_count == 1

        # Rotate server to publish kid-1 + kid-2 and send 5 concurrent requests with kid-2
        active_keys.append(jwk2)
        tok2 = _issue_token(priv2, "kid-2")
        responses = await asyncio.gather(
            *[client.get("/me", headers={"Authorization": f"Bearer {tok2}"}) for _ in range(5)]
        )
        assert all(resp.status_code == 200 for resp in responses)
        assert request_count == 2

        # Unknown kid-3 immediately after forced refresh is blocked by cooldown (0 extra HTTP calls)
        tok3 = _issue_token(priv3, "kid-3")
        r3 = await client.get("/me", headers={"Authorization": f"Bearer {tok3}"})
        assert r3.status_code == 401
        assert r3.headers["www-authenticate"] == "Bearer"
        assert request_count == 2


def test_invalid_tokens_and_alg_confusion_return_401() -> None:
    priv1, jwk1 = _make_keypair("kid-1")
    cfg = IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE)
    jwks = JWKSClient(cfg)
    jwks.seed_jwks({"keys": [jwk1]})
    client = TestClient(_build_app(JWTVerifier(cfg, jwks_client=jwks)))

    expired = _issue_token(priv1, "kid-1", exp_offset=-120)
    wrong_aud = _issue_token(priv1, "kid-1", aud="other-service")
    wrong_iss = _issue_token(priv1, "kid-1", iss="https://evil.example.test")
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


def test_cookie_auth_enforces_csrf_on_unsafe_methods_while_bearer_is_exempt() -> None:
    priv1, jwk1 = _make_keypair("kid-1")
    cfg = IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE)
    jwks = JWKSClient(cfg)
    jwks.seed_jwks({"keys": [jwk1]})
    client = TestClient(_build_app(JWTVerifier(cfg, jwks_client=jwks), cookie_name="id_access"))

    token = _issue_token(priv1, "kid-1")
    csrf_val = secrets.token_urlsafe(16)

    # Safe GET via cookie needs no CSRF header
    get_resp = client.get("/me", headers={"Cookie": f"id_access={token}"})
    assert get_resp.status_code == 200

    # Unsafe POST/PUT/PATCH/DELETE via cookie without/mismatched CSRF -> 403
    assert client.post("/movies", headers={"Cookie": f"id_access={token}"}).status_code == 403
    assert (
        client.put(
            "/movies/m1",
            headers={"Cookie": f"id_access={token}; csrf_token={csrf_val}", "X-CSRF-Token": "wrong-csrf"},
        ).status_code
        == 403
    )
    assert client.patch("/movies/m1", headers={"Cookie": f"id_access={token}"}).status_code == 403
    assert client.delete("/movies/m1", headers={"Cookie": f"id_access={token}"}).status_code == 403

    # Unsafe POST/PATCH/DELETE via cookie with matching double-submit CSRF -> 200
    cookie_csrf_headers = {
        "Cookie": f"id_access={token}; csrf_token={csrf_val}",
        "X-CSRF-Token": csrf_val,
    }
    ok_cookie_post = client.post("/movies", headers=cookie_csrf_headers)
    assert ok_cookie_post.status_code == 200
    assert ok_cookie_post.json() == {"created_by": "user-123"}
    assert client.patch("/movies/m1", headers=cookie_csrf_headers).status_code == 200
    assert client.delete("/movies/m1", headers=cookie_csrf_headers).status_code == 200

    # Unsafe POST via Bearer is CSRF-exempt -> 200
    ok_bearer_post = client.post("/movies", headers={"Authorization": f"Bearer {token}"})
    assert ok_bearer_post.status_code == 200


def test_require_scopes_and_require_roles_enforce_403() -> None:
    priv1, jwk1 = _make_keypair("kid-1")
    cfg = IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE)
    jwks = JWKSClient(cfg)
    jwks.seed_jwks({"keys": [jwk1]})
    client = TestClient(_build_app(JWTVerifier(cfg, jwks_client=jwks)))

    basic_tok = _issue_token(priv1, "kid-1")
    assert client.get("/scoped", headers={"Authorization": f"Bearer {basic_tok}"}).status_code == 403
    assert client.get("/admin", headers={"Authorization": f"Bearer {basic_tok}"}).status_code == 403

    privileged_tok = _issue_token(
        priv1,
        "kid-1",
        extra_claims={"scopes": ["movies:read", "movies:write"], "roles": ["platform:admin"]},
    )
    scoped_ok = client.get("/scoped", headers={"Authorization": f"Bearer {privileged_tok}"})
    assert scoped_ok.status_code == 200
    assert scoped_ok.json()["scopes"] == ["movies:read", "movies:write"]

    admin_ok = client.get("/admin", headers={"Authorization": f"Bearer {privileged_tok}"})
    assert admin_ok.status_code == 200
    assert admin_ok.json()["roles"] == ["platform:admin"]


def test_webhook_signing_and_verification_frontdoor() -> None:
    secret = secrets.token_hex(32)
    cfg = IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE)
    app = _build_app(JWTVerifier(cfg))
    app.state.webhook_secret = secret
    client = TestClient(app)

    payload_bytes = json.dumps(
        {
            "event_id": "evt-001",
            "event_type": "user.deleted",
            "occurred_at": "2026-12-17T12:00:00Z",
            "data": {"user_id": "user-123"},
        }
    ).encode("utf-8")

    now = int(time.time())
    sig_header = sign_webhook_payload(secret, payload_bytes, timestamp=now)
    event = verify_webhook_signature(secret, payload_bytes, sig_header, now=now + 10)
    assert isinstance(event, LifecycleWebhookEvent)
    assert event.event_type == "user.deleted"
    assert event.data == {"user_id": "user-123"}

    http_resp = client.post(
        "/webhooks/identity",
        content=payload_bytes,
        headers={"X-Identity-Signature": sig_header, "Content-Type": "application/json"},
    )
    assert http_resp.status_code == 200
    assert http_resp.json() == {"event_id": "evt-001", "event_type": "user.deleted"}

    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(secret, payload_bytes, sig_header, tolerance_seconds=300, now=now + 301)

    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(secret, b'{"event_id":"tampered"}', sig_header, now=now)

    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(secret, payload_bytes, "malformed-header", now=now)

    bad_json_sig = sign_webhook_payload(secret, b"not-json", timestamp=now)
    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(secret, b"not-json", bad_json_sig, now=now)

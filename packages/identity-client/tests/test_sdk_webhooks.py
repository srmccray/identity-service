"""Blackbox tests for SDK cookie/CSRF enforcement, RBAC guards, and webhook signatures."""

from __future__ import annotations

import json
import secrets
import time

import pytest
from fastapi.testclient import TestClient
from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    LifecycleWebhookEvent,
    WebhookVerificationError,
    sign_webhook_payload,
    verify_webhook_signature,
)
from test_sdk_frontdoor import AUDIENCE, ISSUER, build_app, issue_token, make_keypair


def test_cookie_auth_enforces_csrf_on_unsafe_methods_while_bearer_is_exempt() -> None:
    priv1, jwk1 = make_keypair("kid-1")
    cfg = IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE)
    jwks = JWKSClient(cfg)
    jwks.seed_jwks({"keys": [jwk1]})
    client = TestClient(build_app(JWTVerifier(cfg, jwks_client=jwks), cookie_name="id_access"))

    token = issue_token(priv1, "kid-1")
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
    priv1, jwk1 = make_keypair("kid-1")
    cfg = IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE)
    jwks = JWKSClient(cfg)
    jwks.seed_jwks({"keys": [jwk1]})
    client = TestClient(build_app(JWTVerifier(cfg, jwks_client=jwks)))

    basic_tok = issue_token(priv1, "kid-1")
    assert client.get("/scoped", headers={"Authorization": f"Bearer {basic_tok}"}).status_code == 403
    assert client.get("/admin", headers={"Authorization": f"Bearer {basic_tok}"}).status_code == 403

    privileged_tok = issue_token(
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
    app = build_app(JWTVerifier(cfg))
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

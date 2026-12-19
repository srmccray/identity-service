"""Executable pytest-bdd scenarios for US-0005 identity-client SDK (ADR-0006)."""

from __future__ import annotations

import json
import secrets
import time
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pytest_bdd import given, parsers, scenarios, then, when

from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    LifecycleWebhookEvent,
    Principal,
    WebhookVerificationError,
    create_principal_dependency,
    sign_webhook_payload,
    verify_webhook_signature,
)

scenarios("sdk_verification.feature")

ISSUER = "https://auth.example.test"


def _gen_key(kid: str) -> tuple[Ed25519PrivateKey, dict[str, Any]]:
    priv = Ed25519PrivateKey.generate()
    jwk = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(priv.public_key()))
    jwk["kid"] = kid
    jwk["use"] = "sig"
    jwk["alg"] = "EdDSA"
    return priv, jwk


@pytest.fixture
def sdk_bdd_ctx() -> dict[str, Any]:
    return {}


@given(
    parsers.parse(
        'a downstream FastAPI app configured with "identity_client" '
        'targeting audience "{audience}"'
    )
)
def step_setup_app(sdk_bdd_ctx: dict[str, Any], audience: str) -> None:
    priv1, jwk1 = _gen_key("kid-1")
    sdk_bdd_ctx["keys"] = {"kid-1": priv1}
    sdk_bdd_ctx["jwks"] = [jwk1]
    sdk_bdd_ctx["http_calls"] = 0
    sdk_bdd_ctx["audience"] = audience

    def handler(_request: httpx.Request) -> httpx.Response:
        sdk_bdd_ctx["http_calls"] += 1
        return httpx.Response(200, json={"keys": list(sdk_bdd_ctx["jwks"])})

    cfg = IdentityClientConfig(issuer=ISSUER, audience=audience)
    jwks_client = JWKSClient(cfg, transport=httpx.MockTransport(handler))
    verifier = JWTVerifier(cfg, jwks_client=jwks_client)
    dep = create_principal_dependency(verifier)

    app = FastAPI()

    @app.get("/protected")
    async def protected(principal: Principal = Depends(dep)) -> dict[str, Any]:
        return principal.model_dump()

    sdk_bdd_ctx["jwks_client"] = jwks_client
    sdk_bdd_ctx["client"] = TestClient(app)


@given("JWKS public keys are cached in the verifier")
def step_seed_jwks(sdk_bdd_ctx: dict[str, Any]) -> None:
    sdk_bdd_ctx["jwks_client"].seed_jwks({"keys": list(sdk_bdd_ctx["jwks"])})


@when(
    parsers.parse(
        'a client calls a protected route with a valid EdDSA Bearer token for "{audience}"'
    )
)
def step_call_valid_token(sdk_bdd_ctx: dict[str, Any], audience: str) -> None:
    priv1 = sdk_bdd_ctx["keys"]["kid-1"]
    token = jwt.encode(
        {
            "sub": "usr-42",
            "email": "priya@example.test",
            "aud": audience,
            "iss": ISSUER,
            "exp": int(time.time()) + 300,
            "roles": ["user"],
            "amr": ["pwd"],
        },
        priv1,
        algorithm="EdDSA",
        headers={"kid": "kid-1"},
    )
    sdk_bdd_ctx["response"] = sdk_bdd_ctx["client"].get(
        "/protected",
        headers={"Authorization": f"Bearer {token}"},
    )


@then(
    'the route receives a typed Principal containing "sub", "email", "roles", and "amr" '
    "with zero outbound HTTP or DB calls"
)
def step_verify_principal_no_http(sdk_bdd_ctx: dict[str, Any]) -> None:
    resp = sdk_bdd_ctx["response"]
    assert resp.status_code == 200
    data = resp.json()
    for key in ("sub", "email", "roles", "amr"):
        assert key in data
    assert data["sub"] == "usr-42"
    assert sdk_bdd_ctx["http_calls"] == 0


@then('tokens with an expired "exp" or wrong "aud" return 401 Unauthorized')
def step_verify_expired_and_wrong_aud(sdk_bdd_ctx: dict[str, Any]) -> None:
    priv1 = sdk_bdd_ctx["keys"]["kid-1"]
    now = int(time.time())
    expired_tok = jwt.encode(
        {"sub": "usr-42", "aud": sdk_bdd_ctx["audience"], "iss": ISSUER, "exp": now - 60},
        priv1,
        algorithm="EdDSA",
        headers={"kid": "kid-1"},
    )
    wrong_aud_tok = jwt.encode(
        {"sub": "usr-42", "aud": "wrong-audience", "iss": ISSUER, "exp": now + 300},
        priv1,
        algorithm="EdDSA",
        headers={"kid": "kid-1"},
    )
    for tok in (expired_tok, wrong_aud_tok):
        res = sdk_bdd_ctx["client"].get(
            "/protected", headers={"Authorization": f"Bearer {tok}"}
        )
        assert res.status_code == 401


@given(
    'identity-service rotates to a new Ed25519 key "kid-2" '
    'while retaining "kid-1" in "/.well-known/jwks.json"'
)
def step_rotate_to_kid2(sdk_bdd_ctx: dict[str, Any]) -> None:
    step_setup_app(sdk_bdd_ctx, "movie-ranking-api")
    step_seed_jwks(sdk_bdd_ctx)
    priv2, jwk2 = _gen_key("kid-2")
    sdk_bdd_ctx["keys"]["kid-2"] = priv2
    sdk_bdd_ctx["jwks"].append(jwk2)


@when('a downstream route receives a token signed with unknown "kid-2"')
def step_send_kid2_token(sdk_bdd_ctx: dict[str, Any]) -> None:
    priv2 = sdk_bdd_ctx["keys"]["kid-2"]
    tok2 = jwt.encode(
        {
            "sub": "usr-99",
            "aud": "movie-ranking-api",
            "iss": ISSUER,
            "exp": int(time.time()) + 300,
        },
        priv2,
        algorithm="EdDSA",
        headers={"kid": "kid-2"},
    )
    sdk_bdd_ctx["response"] = sdk_bdd_ctx["client"].get(
        "/protected",
        headers={"Authorization": f"Bearer {tok2}"},
    )


@then(
    '"identity_client" refreshes the JWKS endpoint once '
    "with rate-limited single-flight protection and validates the token cleanly"
)
def step_verify_single_refresh(sdk_bdd_ctx: dict[str, Any]) -> None:
    assert sdk_bdd_ctx["response"].status_code == 200
    assert sdk_bdd_ctx["response"].json()["sub"] == "usr-99"
    assert sdk_bdd_ctx["http_calls"] == 1


@given(
    'a webhook payload for event "user.deleted" signed with timestamp '
    'and HMAC-SHA256 header "X-Identity-Signature"'
)
def step_prepare_webhook(sdk_bdd_ctx: dict[str, Any]) -> None:
    secret = secrets.token_hex(32)
    ts = int(time.time())
    body = json.dumps(
        {
            "event_id": "evt-bdd-1",
            "event_type": "user.deleted",
            "occurred_at": "2026-12-17T12:00:00Z",
            "data": {"user_id": "usr-42"},
        }
    ).encode("utf-8")
    sdk_bdd_ctx["webhook_secret"] = secret
    sdk_bdd_ctx["webhook_ts"] = ts
    sdk_bdd_ctx["webhook_body"] = body
    sdk_bdd_ctx["webhook_sig"] = sign_webhook_payload(secret, body, timestamp=ts)


@when('the downstream webhook endpoint validates the request via "verify_webhook_signature"')
def step_validate_webhook(sdk_bdd_ctx: dict[str, Any]) -> None:
    sdk_bdd_ctx["webhook_event"] = verify_webhook_signature(
        sdk_bdd_ctx["webhook_secret"],
        sdk_bdd_ctx["webhook_body"],
        sdk_bdd_ctx["webhook_sig"],
        now=sdk_bdd_ctx["webhook_ts"],
    )


@then("authentic payloads within the replay window return a typed LifecycleWebhookEvent")
def step_assert_webhook_event(sdk_bdd_ctx: dict[str, Any]) -> None:
    event = sdk_bdd_ctx["webhook_event"]
    assert isinstance(event, LifecycleWebhookEvent)
    assert event.event_id == "evt-bdd-1"
    assert event.event_type == "user.deleted"


@then("tampered bodies or timestamps outside the tolerance window raise WebhookVerificationError")
def step_assert_webhook_rejections(sdk_bdd_ctx: dict[str, Any]) -> None:
    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(
            sdk_bdd_ctx["webhook_secret"],
            sdk_bdd_ctx["webhook_body"] + b" ",
            sdk_bdd_ctx["webhook_sig"],
            now=sdk_bdd_ctx["webhook_ts"],
        )
    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(
            sdk_bdd_ctx["webhook_secret"],
            sdk_bdd_ctx["webhook_body"],
            sdk_bdd_ctx["webhook_sig"],
            tolerance_seconds=300,
            now=sdk_bdd_ctx["webhook_ts"] + 301,
        )

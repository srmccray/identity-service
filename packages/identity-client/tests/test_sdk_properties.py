"""Generative Hypothesis property tests for JWT and webhook verification invariants (ADR-0009)."""

from __future__ import annotations

import json
import secrets
import string
import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from hypothesis import given, settings
from hypothesis import strategies as st

from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    TokenVerificationError,
    WebhookVerificationError,
    sign_webhook_payload,
    verify_webhook_signature,
)

ISSUER = "https://auth.example.test"
AUDIENCE = "movie-ranking-api"

_TEST_PRIVATE_KEY = Ed25519PrivateKey.generate()
_TEST_JWK: dict[str, Any] = {
    **json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(_TEST_PRIVATE_KEY.public_key())),
    "kid": "prop-kid-1",
    "use": "sig",
    "alg": "EdDSA",
}


def _make_verifier() -> JWTVerifier:
    cfg = IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE)
    jwks = JWKSClient(cfg)
    jwks.seed_jwks({"keys": [_TEST_JWK]})
    return JWTVerifier(cfg, jwks_client=jwks)


def _flip_base64url_char(segment: str, index: int) -> str:
    alphabet = string.ascii_uppercase + string.ascii_lowercase + string.digits + "-_"
    pos = index % len(segment)
    current = segment[pos]
    replacement = alphabet[(alphabet.index(current) + 1) % len(alphabet)] if current in alphabet else "A"
    return segment[:pos] + replacement + segment[pos + 1 :]


@settings(max_examples=30, deadline=None)
@given(
    segment_choice=st.sampled_from([1, 2]),
    char_index=st.integers(min_value=0, max_value=1000),
)
async def test_any_jwt_payload_or_signature_mutation_is_rejected(
    segment_choice: int,
    char_index: int,
) -> None:
    verifier = _make_verifier()
    token = jwt.encode(
        {"sub": "prop-user", "aud": AUDIENCE, "iss": ISSUER, "exp": int(time.time()) + 600},
        _TEST_PRIVATE_KEY,
        algorithm="EdDSA",
        headers={"kid": "prop-kid-1"},
    )
    parts = token.split(".")
    parts[segment_choice] = _flip_base64url_char(parts[segment_choice], char_index)
    mutated = ".".join(parts)

    with pytest.raises(TokenVerificationError):
        await verifier.verify_token(mutated)


@settings(max_examples=25, deadline=None)
@given(wrong_aud=st.text(min_size=1, max_size=40).filter(lambda s: s != AUDIENCE))
async def test_any_audience_mismatch_is_rejected(wrong_aud: str) -> None:
    verifier = _make_verifier()
    token = jwt.encode(
        {"sub": "prop-user", "aud": wrong_aud, "iss": ISSUER, "exp": int(time.time()) + 600},
        _TEST_PRIVATE_KEY,
        algorithm="EdDSA",
        headers={"kid": "prop-kid-1"},
    )
    with pytest.raises(TokenVerificationError):
        await verifier.verify_token(token)


@settings(max_examples=25, deadline=None)
@given(seconds_expired=st.integers(min_value=2, max_value=10_000_000))
async def test_any_expired_timestamp_is_rejected(seconds_expired: int) -> None:
    verifier = _make_verifier()
    token = jwt.encode(
        {"sub": "prop-user", "aud": AUDIENCE, "iss": ISSUER, "exp": int(time.time()) - seconds_expired},
        _TEST_PRIVATE_KEY,
        algorithm="EdDSA",
        headers={"kid": "prop-kid-1"},
    )
    with pytest.raises(TokenVerificationError):
        await verifier.verify_token(token)


@settings(max_examples=30, deadline=None)
@given(
    extra_suffix=st.binary(min_size=1, max_size=64),
    drift_seconds=st.integers(min_value=301, max_value=1_000_000),
    direction=st.sampled_from([-1, 1]),
)
def test_webhook_tampering_or_drift_is_always_rejected(
    extra_suffix: bytes,
    drift_seconds: int,
    direction: int,
) -> None:
    secret = secrets.token_hex(24)
    ts = 1_800_000_000
    body = json.dumps(
        {
            "event_id": "evt-prop",
            "event_type": "user.updated",
            "occurred_at": "2026-12-17T12:00:00Z",
            "data": {"user_id": "prop-user"},
        }
    ).encode("utf-8")
    sig = sign_webhook_payload(secret, body, timestamp=ts)

    event = verify_webhook_signature(secret, body, sig, tolerance_seconds=300, now=ts)
    assert event.event_id == "evt-prop"

    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(secret, body + extra_suffix, sig, tolerance_seconds=300, now=ts)

    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(
            secret,
            body,
            sig,
            tolerance_seconds=300,
            now=ts + (direction * drift_seconds),
        )

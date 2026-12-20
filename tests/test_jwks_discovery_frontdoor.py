"""Blackbox frontdoor tests for Ed25519 JWKS, OIDC Discovery, and key rotation."""

from __future__ import annotations

import base64
import json
import secrets
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from fastapi.testclient import TestClient
from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    TokenVerificationError,
)

from authn.keyring import Ed25519Keyring
from composition.app import create_app
from core.config import Settings
from core.errors import UnauthorizedError, ValidationDomainError

ISSUER = "https://auth.example.test"
AUDIENCE = "movie-ranking-api"
EXPECTED_CACHE_CONTROL = "public, max-age=300, stale-while-revalidate=3600"


def _to_pkcs8_pem(private_key: Ed25519PrivateKey) -> str:
    return private_key.private_bytes(
        encoding=Encoding.PEM,
        format=PrivateFormat.PKCS8,
        encryption_algorithm=NoEncryption(),
    ).decode("utf-8")


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _tamper_signature(token: str) -> str:
    header_b64, payload_b64, sig_b64 = token.split(".")
    flipped = ("A" if sig_b64[0] != "A" else "B") + sig_b64[1:]
    return f"{header_b64}.{payload_b64}.{flipped}"


def _rewrite_header(token: str, updates: dict[str, Any]) -> str:
    header_b64, payload_b64, sig_b64 = token.split(".")
    padded = header_b64 + "=" * (-len(header_b64) % 4)
    header = json.loads(base64.urlsafe_b64decode(padded))
    header.update(updates)
    new_header_b64 = _b64url_encode(
        json.dumps(header, separators=(",", ":")).encode("utf-8")
    )
    return f"{new_header_b64}.{payload_b64}.{sig_b64}"


def test_openid_configuration_and_jwks_frontdoor_headers_and_fields() -> None:
    key_1 = Ed25519PrivateKey.generate()
    key_2 = Ed25519PrivateKey.generate()
    keyring = Ed25519Keyring.from_private_keys(
        active_kid="kid-active",
        keys={"kid-active": key_1, "kid-retiring": key_2},
        issuer=ISSUER,
    )
    app = create_app(
        Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:", issuer=ISSUER),
        keyring=keyring,
    )
    client = TestClient(app)

    disco_resp = client.get("/.well-known/openid-configuration")
    assert disco_resp.status_code == 200
    assert disco_resp.headers["cache-control"] == EXPECTED_CACHE_CONTROL
    disco = disco_resp.json()
    assert disco == {
        "issuer": ISSUER,
        "authorization_endpoint": f"{ISSUER}/oauth/authorize",
        "token_endpoint": f"{ISSUER}/oauth/token",
        "userinfo_endpoint": f"{ISSUER}/oauth/userinfo",
        "jwks_uri": f"{ISSUER}/.well-known/jwks.json",
        "response_types_supported": ["code"],
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["EdDSA"],
        "code_challenge_methods_supported": ["S256"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
        "scopes_supported": ["openid", "profile", "email", "offline_access"],
    }

    jwks_resp = client.get("/.well-known/jwks.json")
    assert jwks_resp.status_code == 200
    assert jwks_resp.headers["cache-control"] == EXPECTED_CACHE_CONTROL
    jwks_body = jwks_resp.json()
    keys = jwks_body["keys"]
    assert [entry["kid"] for entry in keys] == ["kid-active", "kid-retiring"]
    for entry in keys:
        assert entry["kty"] == "OKP"
        assert entry["crv"] == "Ed25519"
        assert entry["use"] == "sig"
        assert entry["alg"] == "EdDSA"
        assert isinstance(entry["x"], str) and entry["x"]
        assert "d" not in entry


def test_settings_json_formats_and_ephemeral_fallback() -> None:
    key_a = Ed25519PrivateKey.generate()
    key_b = Ed25519PrivateKey.generate()

    dict_payload = json.dumps(
        {
            "active_kid": "k-dict-2",
            "keys": {
                "k-dict-1": _to_pkcs8_pem(key_a),
                "k-dict-2": _to_pkcs8_pem(key_b),
            },
        }
    )
    app_dict = create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+aiosqlite:///:memory:",
            issuer=ISSUER,
            ed25519_signing_keys_json=dict_payload,
        )
    )
    assert app_dict.state.keyring.active_kid == "k-dict-2"
    assert app_dict.state.keyring.retiring_kids == ("k-dict-1",)

    list_payload = json.dumps(
        [
            {"kid": "k-list-1", "private_key_pem": _to_pkcs8_pem(key_a), "active": False},
            {"kid": "k-list-2", "private_key_pem": _to_pkcs8_pem(key_b), "active": True},
        ]
    )
    app_list = create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+aiosqlite:///:memory:",
            issuer=ISSUER,
            ed25519_signing_keys_json=list_payload,
        )
    )
    assert app_list.state.keyring.active_kid == "k-list-2"
    assert app_list.state.keyring.retiring_kids == ("k-list-1",)

    app_ephemeral = create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+aiosqlite:///:memory:",
            issuer=ISSUER,
            ed25519_signing_keys_json="",
        )
    )
    ephemeral_jwks = TestClient(app_ephemeral).get("/.well-known/jwks.json").json()
    assert len(ephemeral_jwks["keys"]) == 1
    assert "d" not in ephemeral_jwks["keys"][0]

    with pytest.raises(ValidationDomainError):
        Ed25519Keyring.from_json("{bad-json", issuer=ISSUER)


async def test_identity_client_verifies_tokens_across_key_rotation_via_asgi() -> None:
    key_1 = Ed25519PrivateKey.generate()
    keyring = Ed25519Keyring.from_private_keys(
        active_kid="kid-1",
        keys={"kid-1": key_1},
        issuer=ISSUER,
    )
    app = create_app(
        Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:", issuer=ISSUER),
        keyring=keyring,
    )

    transport = httpx.ASGITransport(app=app)
    config = IdentityClientConfig(
        issuer=ISSUER,
        audience=AUDIENCE,
        refresh_cooldown_seconds=0,
    )
    jwks_client = JWKSClient(config, transport=transport)
    verifier = JWTVerifier(config, jwks_client=jwks_client)

    token_kid_1 = app.state.keyring.mint_access_token(
        sub="user-elena-1",
        aud=AUDIENCE,
        email="elena@example.test",
        roles=["member", "admin"],
        scopes=["movies:read", "movies:write"],
        amr=["pwd"],
        workspace_id="ws-42",
    )
    principal_1 = await verifier.verify_token(token_kid_1)
    assert principal_1.sub == "user-elena-1"
    assert principal_1.email == "elena@example.test"
    assert principal_1.aud == AUDIENCE
    assert principal_1.iss == ISSUER
    assert principal_1.roles == ["member", "admin"]
    assert principal_1.scopes == ["movies:read", "movies:write"]
    assert principal_1.amr == ["pwd"]
    assert principal_1.workspace_id == "ws-42"

    # Rotate active key to kid-2; kid-1 becomes retiring and remains published.
    app.state.keyring.rotate_key("kid-2", Ed25519PrivateKey.generate())
    token_kid_2 = app.state.keyring.mint_access_token(
        sub="user-elena-1",
        aud=AUDIENCE,
        email="elena@example.test",
        roles=["member"],
        scopes=["movies:read"],
        amr=["pwd", "mfa"],
    )

    principal_2 = await verifier.verify_token(token_kid_2)
    assert principal_2.sub == "user-elena-1"
    assert principal_2.amr == ["pwd", "mfa"]

    # Token signed by retiring kid-1 remains valid during overlapping rotation window.
    principal_1_after_rotation = await verifier.verify_token(token_kid_1)
    assert principal_1_after_rotation.sub == "user-elena-1"

    async with httpx.AsyncClient(transport=transport, base_url=ISSUER) as http_client:
        jwks_resp = await http_client.get("/.well-known/jwks.json")
        assert jwks_resp.status_code == 200
        kids = [item["kid"] for item in jwks_resp.json()["keys"]]
        assert kids == ["kid-2", "kid-1"]
        assert all("d" not in item for item in jwks_resp.json()["keys"])


async def test_id_token_and_fail_closed_verification() -> None:
    keyring = Ed25519Keyring.generate(issuer=ISSUER, kid="kid-main")
    app = create_app(
        Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:", issuer=ISSUER),
        keyring=keyring,
    )
    nonce = secrets.token_urlsafe(12)
    id_token = keyring.mint_id_token(
        sub="user-99",
        aud=AUDIENCE,
        email="elena@example.test",
        email_verified=True,
        nonce=nonce,
        amr=["google"],
    )
    claims = keyring.verify_token(id_token, audience=AUDIENCE)
    assert claims["sub"] == "user-99"
    assert claims["email_verified"] is True
    assert claims["nonce"] == nonce
    assert claims["amr"] == ["google"]

    access_token = keyring.mint_access_token(sub="user-99", aud=AUDIENCE)
    verifier = JWTVerifier(
        IdentityClientConfig(issuer=ISSUER, audience=AUDIENCE, refresh_cooldown_seconds=0),
        transport=httpx.ASGITransport(app=app),
    )

    # Wrong audience fails closed on both keyring and SDK verifier
    with pytest.raises(UnauthorizedError):
        keyring.verify_token(access_token, audience="other-service")

    wrong_aud_token = keyring.mint_access_token(sub="user-99", aud="other-service")
    with pytest.raises(TokenVerificationError):
        await verifier.verify_token(wrong_aud_token)

    # Tampered signature fails closed
    tampered = _tamper_signature(access_token)
    with pytest.raises(UnauthorizedError):
        keyring.verify_token(tampered, audience=AUDIENCE)
    with pytest.raises(TokenVerificationError):
        await verifier.verify_token(tampered)

    # Unknown kid fails closed
    unknown_kid_token = _rewrite_header(access_token, {"kid": "kid-unknown"})
    with pytest.raises(UnauthorizedError):
        keyring.verify_token(unknown_kid_token, audience=AUDIENCE)
    with pytest.raises(TokenVerificationError):
        await verifier.verify_token(unknown_kid_token)

    # Non-EdDSA algorithm fails closed
    hs_token = jwt.encode(
        {"iss": ISSUER, "sub": "user-99", "aud": AUDIENCE, "exp": 4102444800},
        secrets.token_hex(16),
        algorithm="HS256",
        headers={"kid": "kid-main"},
    )
    with pytest.raises(UnauthorizedError):
        keyring.verify_token(hs_token, audience=AUDIENCE)
    with pytest.raises(TokenVerificationError):
        await verifier.verify_token(hs_token)

    # Expired token fails closed
    expired_token = keyring.mint_access_token(
        sub="user-99",
        aud=AUDIENCE,
        expires_in_seconds=-30,
    )
    with pytest.raises(UnauthorizedError):
        keyring.verify_token(expired_token, audience=AUDIENCE)
    with pytest.raises(TokenVerificationError):
        await verifier.verify_token(expired_token)

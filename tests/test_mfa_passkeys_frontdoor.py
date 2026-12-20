"""Blackbox frontdoor tests for RFC 6238 TOTP MFA and real WebAuthn Passkeys."""

from __future__ import annotations

import hashlib
import json
import secrets
import struct
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import cbor2
import pytest
from alembic.config import Config
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from alembic import command
from authn.keyring import Ed25519Keyring
from authn.passkeys import b64url_encode
from authn.totp import compute_totp_code
from composition.app import create_app
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent
ISSUER = "https://auth.stephenmccray.com"
RP_ID = "auth.stephenmccray.com"


class _SoftwareAuthenticator:
    """Real ECDSA P-256 WebAuthn software authenticator for blackbox ceremony tests."""

    def __init__(self, *, rp_id: str, origin: str) -> None:
        self.rp_id = rp_id
        self.origin = origin
        self.priv = ec.generate_private_key(ec.SECP256R1())
        self.cred_id = secrets.token_bytes(32)
        nums = self.priv.public_key().public_numbers()
        self.cose_key = cbor2.dumps(
            {
                1: 2,  # kty: EC2
                3: -7,  # alg: ES256
                -1: 1,  # crv: P-256
                -2: nums.x.to_bytes(32, "big"),
                -3: nums.y.to_bytes(32, "big"),
            }
        )

    def make_registration(self, challenge_b64: str, *, sign_count: int = 1) -> dict[str, Any]:
        rp_hash = hashlib.sha256(self.rp_id.encode("utf-8")).digest()
        flags = bytes([0x41])  # UP + AT
        attested = bytes(16) + struct.pack(">H", len(self.cred_id)) + self.cred_id + self.cose_key
        auth_data = rp_hash + flags + struct.pack(">I", sign_count) + attested
        att_obj = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
        client_data = json.dumps(
            {"type": "webauthn.create", "challenge": challenge_b64, "origin": self.origin}
        ).encode("utf-8")
        cid_b64 = b64url_encode(self.cred_id)
        return {
            "id": cid_b64,
            "rawId": cid_b64,
            "type": "public-key",
            "response": {
                "attestationObject": b64url_encode(att_obj),
                "clientDataJSON": b64url_encode(client_data),
            },
        }

    def make_assertion(
        self, challenge_b64: str, *, sign_count: int, origin: str | None = None
    ) -> dict[str, Any]:
        rp_hash = hashlib.sha256(self.rp_id.encode("utf-8")).digest()
        auth_data = rp_hash + bytes([0x01]) + struct.pack(">I", sign_count)
        client_data = json.dumps(
            {
                "type": "webauthn.get",
                "challenge": challenge_b64,
                "origin": origin or self.origin,
            }
        ).encode("utf-8")
        signed = auth_data + hashlib.sha256(client_data).digest()
        sig = self.priv.sign(signed, ec.ECDSA(hashes.SHA256()))
        cid_b64 = b64url_encode(self.cred_id)
        return {
            "id": cid_b64,
            "rawId": cid_b64,
            "type": "public-key",
            "response": {
                "authenticatorData": b64url_encode(auth_data),
                "clientDataJSON": b64url_encode(client_data),
                "signature": b64url_encode(sig),
            },
        }


@pytest.fixture
def mfa_env(tmp_path: Path) -> Iterator[tuple[TestClient, Ed25519Keyring]]:
    db_file = tmp_path / "mfa.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    keyring = Ed25519Keyring.generate(issuer=ISSUER)
    app = create_app(
        settings=Settings(_env_file=None, database_url=db_url, issuer=ISSUER),
        keyring=keyring,
    )
    with TestClient(app) as client:
        yield client, keyring


def test_totp_enrollment_step_up_replay_guard_and_recovery_codes(
    mfa_env: tuple[TestClient, Ed25519Keyring],
) -> None:
    client, keyring = mfa_env
    pw = f"Secret-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": "elena@example.com", "password": pw}).status_code == 201
    tok = client.post("/v1/auth/login", json={"email": "elena@example.com", "password": pw}).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # Enroll TOTP
    enroll = client.post("/v1/auth/mfa/totp/enroll", headers=headers)
    assert enroll.status_code == 200
    secret = enroll.json()["secret"]
    assert enroll.json()["otpauth_uri"].startswith("otpauth://totp/")

    # Confirm with current step code
    step_now = int(time.time() // 30)
    code_now = compute_totp_code(secret, step_now)
    confirm = client.post("/v1/auth/mfa/totp/confirm", headers=headers, json={"code": code_now})
    assert confirm.status_code == 200
    recovery_codes = confirm.json()["recovery_codes"]
    assert len(recovery_codes) == 8

    # Login now requires MFA step-up
    login_step = client.post("/v1/auth/login", json={"email": "elena@example.com", "password": pw})
    assert login_step.status_code == 200
    assert login_step.json()["mfa_required"] is True
    challenge = login_step.json()["mfa_challenge_token"]

    # Replaying the exact same step code fails with 401
    replay = client.post(
        "/v1/auth/mfa/totp/verify",
        json={"mfa_challenge_token": challenge, "code": code_now},
    )
    assert replay.status_code == 401

    # Valid next-step code succeeds and mints token with amr=["pwd", "otp"]
    next_code = compute_totp_code(secret, step_now + 1)
    verified = client.post(
        "/v1/auth/mfa/totp/verify",
        json={"mfa_challenge_token": challenge, "code": next_code},
    )
    assert verified.status_code == 200
    claims = keyring.verify_token(verified.json()["access_token"])
    assert "otp" in claims["amr"]
    assert "pwd" in claims["amr"]

    # Recovery code works once, replay fails with 401
    login2 = client.post("/v1/auth/login", json={"email": "elena@example.com", "password": pw}).json()
    rc = recovery_codes[0]
    rc_ok = client.post(
        "/v1/auth/mfa/totp/verify",
        json={"mfa_challenge_token": login2["mfa_challenge_token"], "code": rc},
    )
    assert rc_ok.status_code == 200
    login3 = client.post("/v1/auth/login", json={"email": "elena@example.com", "password": pw}).json()
    rc_replay = client.post(
        "/v1/auth/mfa/totp/verify",
        json={"mfa_challenge_token": login3["mfa_challenge_token"], "code": rc},
    )
    assert rc_replay.status_code == 401


def test_webauthn_passkey_registration_authentication_and_clone_rejection(
    mfa_env: tuple[TestClient, Ed25519Keyring],
) -> None:
    client, keyring = mfa_env
    pw = f"Secret-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": "passkey@example.com", "password": pw}).status_code == 201
    tok = client.post("/v1/auth/login", json={"email": "passkey@example.com", "password": pw}).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    auth = _SoftwareAuthenticator(rp_id=RP_ID, origin=ISSUER)

    reg_opts = client.post("/v1/auth/passkeys/register/options", headers=headers).json()
    reg_cred = auth.make_registration(reg_opts["challenge"], sign_count=5)
    reg_res = client.post(
        "/v1/auth/passkeys/register/verify",
        headers=headers,
        json={"challenge": reg_opts["challenge"], "credential": reg_cred, "label": "MacBook"},
    )
    assert reg_res.status_code == 201
    assert reg_res.json()["label"] == "MacBook"

    # Authenticate with advancing sign_count=6 -> 200 + amr=["hwk"]
    auth_opts = client.post("/v1/auth/passkeys/authenticate/options").json()
    assertion = auth.make_assertion(auth_opts["challenge"], sign_count=6)
    auth_res = client.post(
        "/v1/auth/passkeys/authenticate/verify",
        json={"challenge": auth_opts["challenge"], "credential": assertion},
    )
    assert auth_res.status_code == 200
    claims = keyring.verify_token(auth_res.json()["access_token"])
    assert claims["amr"] == ["hwk"]

    # Wrong origin rejected with 401
    bad_opts = client.post("/v1/auth/passkeys/authenticate/options").json()
    bad_origin = auth.make_assertion(
        bad_opts["challenge"], sign_count=7, origin="https://evil.example.com"
    )
    assert (
        client.post(
            "/v1/auth/passkeys/authenticate/verify",
            json={"challenge": bad_opts["challenge"], "credential": bad_origin},
        ).status_code
        == 401
    )

    # Regressed sign_count (4 <= 6) rejected with 401
    clone_opts = client.post("/v1/auth/passkeys/authenticate/options").json()
    cloned = auth.make_assertion(clone_opts["challenge"], sign_count=4)
    assert (
        client.post(
            "/v1/auth/passkeys/authenticate/verify",
            json={"challenge": clone_opts["challenge"], "credential": cloned},
        ).status_code
        == 401
    )

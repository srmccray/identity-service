"""Executable pytest-bdd scenarios for US-0009 TOTP MFA step-up."""

from __future__ import annotations

import secrets
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from alembic import command
from authn.keyring import Ed25519Keyring
from authn.totp import compute_totp_code
from composition.app import create_app
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent
scenarios("mfa_passkeys.feature")


@pytest.fixture
def mfa_ctx(tmp_path: Path) -> Iterator[dict[str, Any]]:
    db_file = tmp_path / "bdd_mfa.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    keyring = Ed25519Keyring.generate(issuer="https://auth.example.test")
    app = create_app(
        settings=Settings(_env_file=None, database_url=db_url, issuer="https://auth.example.test"),
        keyring=keyring,
    )
    with TestClient(app) as client:
        yield {"client": client, "keyring": keyring}


@given("Elena enrolls a TOTP factor on her account")
def given_elena_totp(mfa_ctx: dict[str, Any]) -> None:
    client: TestClient = mfa_ctx["client"]
    pw = f"Secret-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": "elena@example.com", "password": pw}).status_code == 201
    tok = client.post("/v1/auth/login", json={"email": "elena@example.com", "password": pw}).json()["access_token"]
    secret = client.post(
        "/v1/auth/mfa/totp/enroll", headers={"Authorization": f"Bearer {tok}"}
    ).json()["secret"]
    step = int(time.time() // 30)
    code = compute_totp_code(secret, step)
    assert client.post(
        "/v1/auth/mfa/totp/confirm",
        headers={"Authorization": f"Bearer {tok}"},
        json={"code": code},
    ).status_code == 200
    mfa_ctx.update({"pw": pw, "secret": secret, "used_step": step, "used_code": code})


@when("Elena signs in and completes the second-factor challenge")
def when_elena_completes_mfa(mfa_ctx: dict[str, Any]) -> None:
    client: TestClient = mfa_ctx["client"]
    step1 = client.post(
        "/v1/auth/login", json={"email": "elena@example.com", "password": mfa_ctx["pw"]}
    ).json()
    assert step1["mfa_required"] is True
    mfa_ctx["challenge"] = step1["mfa_challenge_token"]
    next_code = compute_totp_code(mfa_ctx["secret"], mfa_ctx["used_step"] + 1)
    mfa_ctx["verify_resp"] = client.post(
        "/v1/auth/mfa/totp/verify",
        json={"mfa_challenge_token": mfa_ctx["challenge"], "code": next_code},
    )


@then('the issued EdDSA token includes "amr" containing "otp"')
def then_token_has_otp_amr(mfa_ctx: dict[str, Any]) -> None:
    resp = mfa_ctx["verify_resp"]
    assert resp.status_code == 200
    claims = mfa_ctx["keyring"].verify_token(resp.json()["access_token"])
    assert "otp" in claims["amr"]


@then("invalid or replayed TOTP codes are rejected with 401 Unauthorized")
def then_invalid_or_replayed_401(mfa_ctx: dict[str, Any]) -> None:
    client: TestClient = mfa_ctx["client"]
    login2 = client.post(
        "/v1/auth/login", json={"email": "elena@example.com", "password": mfa_ctx["pw"]}
    ).json()
    bad = client.post(
        "/v1/auth/mfa/totp/verify",
        json={"mfa_challenge_token": login2["mfa_challenge_token"], "code": "000000"},
    )
    assert bad.status_code == 401
    replay = client.post(
        "/v1/auth/mfa/totp/verify",
        json={"mfa_challenge_token": login2["mfa_challenge_token"], "code": mfa_ctx["used_code"]},
    )
    assert replay.status_code == 401

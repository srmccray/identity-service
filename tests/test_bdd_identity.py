"""Executable pytest-bdd frontdoor scenarios for US-0001 user lifecycle & migration."""

from __future__ import annotations

import asyncio
import secrets
import sqlite3
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import bcrypt
import httpx
import jwt
import pytest
from alembic.config import Config as AlembicConfig
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pytest_bdd import given, parsers, scenarios, then, when

from alembic import command as alembic_command
from composition.app import create_app
from core.config import Settings
from identity.email_port import InMemoryEmailSender

REPO_ROOT = Path(__file__).resolve().parent.parent

scenarios("identity_lifecycle.feature")


@dataclass
class IdentityScenarioContext:
    """Shared scenario state for a single US-0001 execution."""

    db_path: Path
    admin_key: str
    private_key: Ed25519PrivateKey
    app: FastAPI
    client: TestClient
    raw_password: str = ""
    response: httpx.Response | None = None
    authenticated_id: str = ""
    migrated_email: str = "elena.v1@example.com"
    email_sender: InMemoryEmailSender = field(default_factory=InMemoryEmailSender)
    google_user_id: str = ""
    google_email: str = "elena.google@example.com"
    bearer_headers: dict[str, str] = field(default_factory=dict)


def _build_ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> IdentityScenarioContext:
    db_path = tmp_path / "bdd_identity.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    alembic_command.upgrade(AlembicConfig(str(REPO_ROOT / "alembic.ini")), "head")

    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()

    def verify_bearer(token: str) -> str:
        claims = jwt.decode(token, public_key, algorithms=["EdDSA"])
        return str(claims["sub"])

    admin_key = secrets.token_urlsafe(24)
    email_sender = InMemoryEmailSender()
    app = create_app(
        Settings(
            _env_file=None,
            database_url=db_url,
            admin_api_key=admin_key,
            use_null_pool=True,
        ),
        bearer_verifier=verify_bearer,
        email_sender=email_sender,
    )
    return IdentityScenarioContext(
        db_path=db_path,
        admin_key=admin_key,
        private_key=private_key,
        app=app,
        client=TestClient(app),
        email_sender=email_sender,
    )


@given(
    parsers.parse('no user exists with email "{email}"'),
    target_fixture="ctx",
)
def fresh_app_without_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, email: str
) -> IdentityScenarioContext:
    ctx = _build_ctx(tmp_path, monkeypatch)
    with sqlite3.connect(ctx.db_path) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM users WHERE email = ?", (email.lower(),)
        ).fetchone()[0]
    assert count == 0
    return ctx


@when(parsers.parse('a client sends POST "/v1/users" with email "{email}" and a valid password'))
def register_account(ctx: IdentityScenarioContext, email: str) -> None:
    ctx.raw_password = f"ElenaPass-{secrets.token_urlsafe(10)}"
    ctx.response = ctx.client.post(
        "/v1/users",
        json={"email": email, "password": ctx.raw_password},
    )


@then(parsers.parse("the response status is {status_code:d}"))
def assert_status_code(ctx: IdentityScenarioContext, status_code: int) -> None:
    assert ctx.response is not None
    assert ctx.response.status_code == status_code


@then(
    'the response JSON includes a canonical UUID "id", "email", "has_password": true, and "linked_identities": []'
)
def assert_registered_profile(ctx: IdentityScenarioContext) -> None:
    assert ctx.response is not None
    payload = ctx.response.json()
    assert str(uuid.UUID(payload["id"])) == payload["id"]
    assert payload["email"] == "elena@example.com"
    assert payload["has_password"] is True
    assert payload["linked_identities"] == []


@then("no plaintext password or hash field appears in the response payload")
def assert_no_secret_leaked(ctx: IdentityScenarioContext) -> None:
    assert ctx.response is not None
    payload = ctx.response.json()
    assert "password" not in payload
    assert "password_hash" not in payload
    assert "hashed_password" not in payload
    assert ctx.raw_password not in ctx.response.text
    assert "$argon2" not in ctx.response.text


@given(
    parsers.parse(
        'an admin imports a movie-ranking v1 user via POST "/v1/admin/migrations/users" '
        'with UUID "{user_uuid}" and a legacy "$2b$12$" bcrypt password hash'
    ),
    target_fixture="ctx",
)
def import_v1_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, user_uuid: str
) -> IdentityScenarioContext:
    ctx = _build_ctx(tmp_path, monkeypatch)
    ctx.raw_password = f"MovieV1-{secrets.token_urlsafe(10)}"
    bcrypt_hash = bcrypt.hashpw(
        ctx.raw_password.encode("utf-8"), bcrypt.gensalt(rounds=12)
    ).decode("utf-8")
    assert bcrypt_hash.startswith("$2b$12$")

    resp = ctx.client.post(
        "/v1/admin/migrations/users",
        headers={"X-Admin-Key": ctx.admin_key},
        json={
            "users": [
                {
                    "id": user_uuid,
                    "email": ctx.migrated_email,
                    "hashed_password": bcrypt_hash,
                    "email_verified": True,
                }
            ]
        },
    )
    assert resp.status_code == 200
    assert resp.json() == {"imported": 1, "skipped": 0}
    return ctx


@when("the user authenticates with their original v1 password")
def authenticate_v1_user(ctx: IdentityScenarioContext) -> None:
    async def _auth() -> str:
        async with ctx.app.state.sessionmaker() as session:
            async with session.begin():
                profile = await ctx.app.state.identity_service.authenticate_password(
                    session,
                    email=ctx.migrated_email,
                    password=ctx.raw_password,
                )
                return profile.id

    ctx.authenticated_id = asyncio.run(_auth())


@then(parsers.parse('authentication succeeds with matching UUID "{user_uuid}"'))
def assert_matching_uuid(ctx: IdentityScenarioContext, user_uuid: str) -> None:
    assert ctx.authenticated_id == user_uuid
    token = jwt.encode({"sub": user_uuid}, ctx.private_key, algorithm="EdDSA")
    me_resp = ctx.client.get("/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["id"] == user_uuid


@then("the stored hash upgrades to Argon2id and subsequent logins verify against Argon2id")
def assert_upgraded_to_argon2id(ctx: IdentityScenarioContext) -> None:
    with sqlite3.connect(ctx.db_path) as conn:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE id = ?", (ctx.authenticated_id,)
        ).fetchone()
    assert row is not None
    assert row[0].startswith("$argon2id$")

    async def _second_auth() -> str:
        async with ctx.app.state.sessionmaker() as session:
            async with session.begin():
                profile = await ctx.app.state.identity_service.authenticate_password(
                    session,
                    email=ctx.migrated_email,
                    password=ctx.raw_password,
                )
                return profile.id

    assert asyncio.run(_second_auth()) == ctx.authenticated_id

    audit_resp = ctx.client.get(
        "/v1/audit-events?event_type=user.password_upgraded",
        headers={"X-Admin-Key": ctx.admin_key},
    )
    assert audit_resp.status_code == 200
    assert audit_resp.json()["total"] == 1


@given(
    'an authenticated Google-born user whose GET "/v1/users/me" reports "has_password": false',
    target_fixture="ctx",
)
def google_born_passwordless_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> IdentityScenarioContext:
    ctx = _build_ctx(tmp_path, monkeypatch)
    user_id = str(uuid.uuid4())
    ctx.google_user_id = user_id
    ctx.google_email = "google.elena@example.com"
    import_resp = ctx.client.post(
        "/v1/admin/migrations/users",
        headers={"X-Admin-Key": ctx.admin_key},
        json={
            "users": [
                {
                    "id": user_id,
                    "email": ctx.google_email,
                    "hashed_password": None,
                    "google_id": "g-sub-bdd-1",
                    "email_verified": True,
                }
            ]
        },
    )
    assert import_resp.status_code == 200
    tok = jwt.encode({"sub": user_id}, ctx.private_key, algorithm="EdDSA")
    ctx.bearer_headers = {"Authorization": f"Bearer {tok}"}
    me_resp = ctx.client.get("/v1/users/me", headers=ctx.bearer_headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["has_password"] is False
    return ctx


@when('the user sends POST "/v1/users/me/password" with a valid new password')
def set_initial_password(ctx: IdentityScenarioContext) -> None:
    ctx.raw_password = f"GoogleSet-{secrets.token_urlsafe(10)}"
    ctx.response = ctx.client.post(
        "/v1/users/me/password",
        headers=ctx.bearer_headers,
        json={"new_password": ctx.raw_password},
    )
    assert ctx.response.status_code == 200


@then(
    'GET "/v1/users/me" reports "has_password": true and POST "/v1/auth/login" succeeds with that password'
)
def verify_password_set_and_login(ctx: IdentityScenarioContext) -> None:
    me_resp = ctx.client.get("/v1/users/me", headers=ctx.bearer_headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["has_password"] is True
    login_resp = ctx.client.post(
        "/v1/auth/login",
        json={"email": ctx.google_email, "password": ctx.raw_password},
    )
    assert login_resp.status_code == 200


@then(
    'requesting POST "/v1/auth/password-reset/request" issues a single-use token that updates the password once and returns 400 on replay'
)
def verify_single_use_password_reset(ctx: IdentityScenarioContext) -> None:
    req_resp = ctx.client.post(
        "/v1/auth/password-reset/request",
        json={"email": ctx.google_email},
    )
    assert req_resp.status_code == 202
    assert len(ctx.email_sender.sent_messages) == 1
    reset_token = ctx.email_sender.sent_messages[-1]["reset_token"]

    updated_pw = f"ResetPass-{secrets.token_urlsafe(10)}"
    confirm_resp = ctx.client.post(
        "/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": updated_pw},
    )
    assert confirm_resp.status_code == 200

    old_login = ctx.client.post(
        "/v1/auth/login",
        json={"email": ctx.google_email, "password": ctx.raw_password},
    )
    assert old_login.status_code == 401
    new_login = ctx.client.post(
        "/v1/auth/login",
        json={"email": ctx.google_email, "password": updated_pw},
    )
    assert new_login.status_code == 200

    replay_resp = ctx.client.post(
        "/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": f"Replay-{secrets.token_urlsafe(10)}"},
    )
    assert replay_resp.status_code == 400

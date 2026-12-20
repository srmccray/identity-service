"""Blackbox frontdoor tests for global user registration, migration, and Argon2id upgrade."""

from __future__ import annotations

import asyncio
import secrets
import sqlite3
import uuid
from pathlib import Path

import bcrypt
import jwt
import pytest
from alembic.config import Config as AlembicConfig
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import select

from alembic import command as alembic_command
from composition.app import BearerVerifier, create_app
from core.config import Settings
from core.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationDomainError,
)
from identity.models import UserModel

REPO_ROOT = Path(__file__).resolve().parent.parent


def _migrate_sqlite(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    alembic_command.upgrade(AlembicConfig(str(REPO_ROOT / "alembic.ini")), "head")
    return db_url


def _build_ed25519_signer_and_verifier() -> tuple[Ed25519PrivateKey, BearerVerifier]:
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()

    def verify_bearer(token: str) -> str:
        claims = jwt.decode(token, public_key, algorithms=["EdDSA"])
        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub:
            raise ValueError("Missing sub claim")
        return sub

    return private_key, verify_bearer


def _build_app(
    db_url: str,
    *,
    admin_api_key: str,
    bearer_verifier: BearerVerifier | None = None,
):
    settings = Settings(
        _env_file=None,
        database_url=db_url,
        admin_api_key=admin_api_key,
        use_null_pool=True,
    )
    return create_app(settings, bearer_verifier=bearer_verifier)


def test_register_user_normalizes_email_and_rejects_duplicates_and_bad_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "register.db"
    db_url = _migrate_sqlite(db_path, monkeypatch)
    admin_key = secrets.token_urlsafe(24)
    app = _build_app(db_url, admin_api_key=admin_key)
    raw_password = f"Pass-{secrets.token_urlsafe(12)}"

    with TestClient(app) as client:
        resp = client.post(
            "/v1/users",
            json={"email": "  Elena.Vance+Movies@Example.COM ", "password": raw_password},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert str(uuid.UUID(body["id"])) == body["id"]
        assert body["email"] == "elena.vance+movies@example.com"
        assert body["email_verified"] is False
        assert body["has_password"] is True
        assert body["is_active"] is True
        assert body["linked_identities"] == []
        assert "password_hash" not in body
        assert "password" not in body
        assert raw_password not in resp.text

        dup_resp = client.post(
            "/v1/users",
            json={"email": "ELENA.VANCE+MOVIES@example.com", "password": raw_password},
        )
        assert dup_resp.status_code == 409
        assert dup_resp.headers["content-type"].startswith("application/problem+json")
        assert dup_resp.json()["type"] == ConflictError.error_type

        short_pw_resp = client.post(
            "/v1/users",
            json={"email": "short@example.com", "password": "short"},
        )
        assert short_pw_resp.status_code == 422
        assert short_pw_resp.json()["type"] == ValidationDomainError.error_type

        bad_email_resp = client.post(
            "/v1/users",
            json={"email": "not-an-email", "password": raw_password},
        )
        assert bad_email_resp.status_code == 422
        assert bad_email_resp.json()["type"] == ValidationDomainError.error_type

        audit_resp = client.get(
            "/v1/audit-events?event_type=user.registered",
            headers={"X-Admin-Key": admin_key},
        )
        assert audit_resp.status_code == 200
        assert audit_resp.json()["total"] == 1
        assert audit_resp.json()["items"][0]["subject_id"] == body["id"]

        verify_resp = client.get(
            "/v1/audit-events/verify",
            headers={"X-Admin-Key": admin_key},
        )
        assert verify_resp.status_code == 200
        assert verify_resp.json()["valid"] is True

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE id = ?", (body["id"],)
        ).fetchone()
    assert row is not None
    assert row[0].startswith("$argon2id$")


def test_v1_migration_preserves_uuid_bcrypt_google_id_and_upgrades_on_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "migration.db"
    db_url = _migrate_sqlite(db_path, monkeypatch)
    admin_key = secrets.token_urlsafe(24)
    private_key, verify_bearer = _build_ed25519_signer_and_verifier()
    app = _build_app(db_url, admin_api_key=admin_key, bearer_verifier=verify_bearer)

    v1_uuid = "11111111-2222-3333-4444-555555555555"
    google_only_uuid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    v1_password = f"LegacyV1-{secrets.token_urlsafe(10)}"
    v1_bcrypt_hash = bcrypt.hashpw(
        v1_password.encode("utf-8"), bcrypt.gensalt(rounds=12)
    ).decode("utf-8")
    assert v1_bcrypt_hash.startswith("$2b$12$")

    migration_payload = {
        "users": [
            {
                "id": v1_uuid,
                "email": "  Migrated.User@Example.COM ",
                "hashed_password": v1_bcrypt_hash,
                "google_id": "google-sub-12345",
                "email_verified": True,
            },
            {
                "id": google_only_uuid,
                "email": "google.only@example.com",
                "hashed_password": None,
                "google_id": "google-sub-99999",
                "email_verified": True,
            },
        ]
    }

    with TestClient(app) as client:
        unauth = client.post("/v1/admin/migrations/users", json=migration_payload)
        assert unauth.status_code == 401
        assert unauth.json()["type"] == UnauthorizedError.error_type

        wrong_key = client.post(
            "/v1/admin/migrations/users",
            headers={"X-Admin-Key": "wrong"},
            json=migration_payload,
        )
        assert wrong_key.status_code == 403
        assert wrong_key.json()["type"] == ForbiddenError.error_type

        first_import = client.post(
            "/v1/admin/migrations/users",
            headers={"X-Admin-Key": admin_key},
            json=migration_payload,
        )
        assert first_import.status_code == 200
        assert first_import.json() == {"imported": 2, "skipped": 0}

        reimport = client.post(
            "/v1/admin/migrations/users",
            headers={"X-Admin-Key": admin_key},
            json=migration_payload,
        )
        assert reimport.status_code == 200
        assert reimport.json() == {"imported": 0, "skipped": 2}

        async def _login_and_check(email: str, password: str) -> str:
            async with app.state.sessionmaker() as session:
                async with session.begin():
                    profile = await app.state.identity_service.authenticate_password(
                        session,
                        email=email,
                        password=password,
                    )
                    assert profile.id == v1_uuid
                    assert profile.has_password is True
                    assert len(profile.linked_identities) == 1
                    assert profile.linked_identities[0].provider == "google"
                    assert profile.linked_identities[0].provider_subject == "google-sub-12345"

                    stored = (
                        await session.execute(
                            select(UserModel.password_hash).where(UserModel.id == v1_uuid)
                        )
                    ).scalar_one()
                    assert stored is not None
                    return stored

        upgraded_hash = asyncio.run(_login_and_check("migrated.user@example.com", v1_password))
        assert upgraded_hash.startswith("$argon2id$")

        second_hash = asyncio.run(_login_and_check("MIGRATED.USER@example.com", v1_password))
        assert second_hash == upgraded_hash

        async def _reject_wrong_password() -> None:
            async with app.state.sessionmaker() as session:
                with pytest.raises(UnauthorizedError):
                    async with session.begin():
                        await app.state.identity_service.authenticate_password(
                            session,
                            email="migrated.user@example.com",
                            password="wrong-password",
                        )

        asyncio.run(_reject_wrong_password())

        audit_resp = client.get(
            "/v1/audit-events?event_type=user.password_upgraded",
            headers={"X-Admin-Key": admin_key},
        )
        assert audit_resp.status_code == 200
        assert audit_resp.json()["total"] == 1
        assert audit_resp.json()["items"][0]["subject_id"] == v1_uuid

        no_auth_me = client.get("/v1/users/me")
        assert no_auth_me.status_code == 401
        assert no_auth_me.json()["type"] == UnauthorizedError.error_type

        token = jwt.encode({"sub": v1_uuid}, private_key, algorithm="EdDSA")
        me_resp = client.get(
            "/v1/users/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_resp.status_code == 200
        me_body = me_resp.json()
        assert me_body["id"] == v1_uuid
        assert me_body["email"] == "migrated.user@example.com"
        assert me_body["email_verified"] is True
        assert me_body["has_password"] is True
        assert len(me_body["linked_identities"]) == 1
        assert me_body["linked_identities"][0]["provider"] == "google"
        assert "password_hash" not in me_body

        google_token = jwt.encode({"sub": google_only_uuid}, private_key, algorithm="EdDSA")
        google_me = client.get(
            "/v1/users/me",
            headers={"Authorization": f"Bearer {google_token}"},
        )
        assert google_me.status_code == 200
        assert google_me.json()["has_password"] is False

        missing_token = jwt.encode({"sub": str(uuid.uuid4())}, private_key, algorithm="EdDSA")
        missing_me = client.get(
            "/v1/users/me",
            headers={"Authorization": f"Bearer {missing_token}"},
        )
        assert missing_me.status_code == 404
        assert missing_me.json()["type"] == NotFoundError.error_type

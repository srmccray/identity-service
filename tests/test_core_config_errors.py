"""Blackbox frontdoor tests for core RFC 7807 errors, SSM config, and database pooling."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.pool import NullPool, StaticPool

from composition.app import create_app
from core.config import Settings
from core.database import create_engine_and_sessionmaker, prepare_async_database_url
from core.errors import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationDomainError,
)


def _build_error_router() -> APIRouter:
    router = APIRouter(prefix="/test-errors")

    class Payload(BaseModel):
        count: int
        email: str

    @router.get("/not-found")
    def raise_not_found() -> None:
        raise NotFoundError("Account was not found.")

    @router.get("/conflict")
    def raise_conflict() -> None:
        raise ConflictError("Email is already registered.")

    @router.get("/unauthorized")
    def raise_unauthorized() -> None:
        raise UnauthorizedError("Invalid credentials.")

    @router.get("/forbidden")
    def raise_forbidden() -> None:
        raise ForbiddenError("Insufficient permissions.")

    @router.get("/domain-validation")
    def raise_domain_validation() -> None:
        raise ValidationDomainError("Password violates policy.")

    @router.get("/unexpected")
    def raise_unexpected() -> None:
        raise RuntimeError("boom internal detail should stay hidden")

    @router.post("/validate")
    def validate_body(payload: Payload) -> dict[str, int | str]:
        return {"count": payload.count, "email": payload.email}

    return router


@pytest.mark.parametrize(
    ("path", "expected_status", "expected_type"),
    [
        ("/test-errors/not-found", 404, NotFoundError.error_type),
        ("/test-errors/conflict", 409, ConflictError.error_type),
        ("/test-errors/unauthorized", 401, UnauthorizedError.error_type),
        ("/test-errors/forbidden", 403, ForbiddenError.error_type),
        ("/test-errors/domain-validation", 422, ValidationDomainError.error_type),
        ("/test-errors/unexpected", 500, AppError.error_type),
    ],
)
def test_rfc7807_domain_and_unexpected_errors(
    path: str, expected_status: int, expected_type: str
) -> None:
    app = create_app(
        Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:"),
        routers=[_build_error_router()],
    )
    client = TestClient(app, raise_server_exceptions=False)
    req_id = f"err-{secrets.token_hex(4)}"

    response = client.get(path, headers={"X-Request-ID": req_id})
    assert response.status_code == expected_status
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.headers["x-request-id"] == req_id

    body = response.json()
    assert body["type"] == expected_type
    assert body["status"] == expected_status
    assert body["instance"] == path
    assert body["request_id"] == req_id
    assert isinstance(body["title"], str) and body["title"]
    assert isinstance(body["detail"], str) and body["detail"]
    if expected_status == 500:
        assert "boom internal detail" not in body["detail"]


def test_rfc7807_request_validation_error_omits_sensitive_input() -> None:
    app = create_app(
        Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:"),
        routers=[_build_error_router()],
    )
    client = TestClient(app)
    secret_input = secrets.token_urlsafe(16)

    response = client.post(
        "/test-errors/validate",
        json={"count": "not-an-int", "email": secret_input},
    )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")

    body = response.json()
    assert body["type"] == "urn:identity-service:error:request-validation"
    assert body["status"] == 422
    assert body["instance"] == "/test-errors/validate"
    assert body["request_id"] == response.headers["x-request-id"]
    assert secret_input not in json.dumps(body)


def test_ssm_cold_start_env_precedence_and_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    ssm_admin_key = secrets.token_urlsafe(20)
    ssm_google_secret = secrets.token_urlsafe(20)
    ssm_signing_json = json.dumps({"kid": "k1", "alg": "EdDSA", "token": secrets.token_hex(8)})
    env_issuer = "https://env-override.example.com"
    db_password = secrets.token_hex(12)

    monkeypatch.setenv("ISSUER", env_issuer)
    monkeypatch.setenv("COOKIE_SECURE", "true")

    seen_prefixes: list[str] = []

    def fake_ssm_loader(prefix: str) -> dict[str, str]:
        seen_prefixes.append(prefix)
        return {
            f"{prefix}/issuer": "https://ssm-ignored.example.com",
            f"{prefix}/database_url": f"postgresql+asyncpg://svc:{db_password}@db.internal:5432/id",
            f"{prefix}/admin_api_key": ssm_admin_key,
            f"{prefix}/google_client_secret": ssm_google_secret,
            f"{prefix}/ed25519_signing_keys_json": ssm_signing_json,
            f"{prefix}/use_null_pool": "true",
        }

    settings = Settings(
        _env_file=None,
        ssm_parameter_prefix="/identity-service/prod",
        ssm_loader=fake_ssm_loader,
    )

    assert seen_prefixes == ["/identity-service/prod"]
    assert settings.issuer == env_issuer
    assert settings.cookie_secure is True
    assert settings.use_null_pool is True
    assert settings.admin_api_key == ssm_admin_key
    assert settings.google_client_secret == ssm_google_secret

    summary = settings.redacted_summary()
    serialized = json.dumps(summary)
    assert ssm_admin_key not in serialized
    assert ssm_google_secret not in serialized
    assert ssm_signing_json not in serialized
    assert db_password not in serialized
    assert summary["database_url"] == "postgresql+asyncpg://svc:***@db.internal:5432/id"
    assert summary["admin_api_key"] == "[REDACTED]"


def test_database_pool_selection(tmp_path: Path) -> None:
    mem_engine, _ = create_engine_and_sessionmaker(
        Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:", use_null_pool=True)
    )
    assert isinstance(mem_engine.pool, StaticPool)

    file_db = tmp_path / "pool.db"
    null_engine, _ = create_engine_and_sessionmaker(
        Settings(_env_file=None, database_url=f"sqlite+aiosqlite:///{file_db}", use_null_pool=True)
    )
    assert isinstance(null_engine.pool, NullPool)


def test_prepare_async_database_url_normalizes_neon_ssl_params() -> None:
    host = "ep-cool.us-east-1.aws.neon.tech"
    query = "sslmode=require&" + "channel_binding=require"
    neon_url = f"postgresql://user:pass@{host}/neondb?{query}"
    clean_url, connect_args = prepare_async_database_url(neon_url)
    assert clean_url == f"postgresql+asyncpg://user:pass@{host}/neondb"
    assert connect_args == {"ssl": True}

    sqlite_url, sqlite_args = prepare_async_database_url("sqlite+aiosqlite:///./.local_dev.db")
    assert sqlite_url == "sqlite+aiosqlite:///./.local_dev.db"
    assert sqlite_args == {"check_same_thread": False}

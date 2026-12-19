"""Blackbox frontdoor tests for the core serverless hexagonal foundation (TASK-0001)."""

from __future__ import annotations

import json
import logging
import secrets
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

from sqlalchemy.pool import NullPool, StaticPool

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi import APIRouter
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from core.app import create_app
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
from core.openapi_export import render_openapi_json, write_openapi_json

REPO_ROOT = Path(__file__).resolve().parent.parent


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


def test_healthz_ok_and_request_id_propagation(caplog: pytest.LogCaptureFixture) -> None:
    app = create_app(Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:"))
    client = TestClient(app)

    with caplog.at_level(logging.INFO, logger="core.http"):
        generated_resp = client.get("/healthz")
        assert generated_resp.status_code == 200
        assert generated_resp.json() == {"status": "ok", "service": "identity-service"}
        gen_id = generated_resp.headers["x-request-id"]
        assert str(uuid.UUID(gen_id)) == gen_id

        custom_id = f"trace-{secrets.token_hex(6)}"
        secret_token = secrets.token_urlsafe(24)
        propagated_resp = client.get(
            "/healthz",
            headers={
                "X-Request-ID": custom_id,
                "Authorization": f"Bearer {secret_token}",
                "Cookie": f"session={secret_token}",
            },
        )
        assert propagated_resp.status_code == 200
        assert propagated_resp.headers["x-request-id"] == custom_id

        invalid_resp = client.get("/healthz", headers={"X-Request-ID": "invalid id with spaces!"})
        assert invalid_resp.status_code == 200
        replaced_id = invalid_resp.headers["x-request-id"]
        assert replaced_id != "invalid id with spaces!"
        assert str(uuid.UUID(replaced_id)) == replaced_id

    log_records = [json.loads(record.message) for record in caplog.records]
    assert len(log_records) == 3
    assert log_records[0]["request_id"] == gen_id
    assert log_records[1]["request_id"] == custom_id
    assert log_records[2]["request_id"] == replaced_id
    assert log_records[1]["path"] == "/healthz"
    assert log_records[1]["status_code"] == 200
    assert secret_token not in caplog.text


async def test_healthz_check_db_ready_and_failure(tmp_path: Path) -> None:
    db_file = tmp_path / "ready.db"
    ok_app = create_app(
        Settings(_env_file=None, database_url=f"sqlite+aiosqlite:///{db_file}", use_null_pool=True)
    )
    async with AsyncClient(transport=ASGITransport(app=ok_app), base_url="http://test") as client:
        ok_resp = await client.get("/healthz?check_db=true")
        assert ok_resp.status_code == 200
        assert ok_resp.json() == {"status": "ok", "service": "identity-service", "db": "ok"}

    missing_dir = tmp_path / "nonexistent_subdir" / "broken.db"
    fail_app = create_app(
        Settings(_env_file=None, database_url=f"sqlite+aiosqlite:///{missing_dir}")
    )
    async with AsyncClient(transport=ASGITransport(app=fail_app), base_url="http://test") as client:
        fail_resp = await client.get("/healthz?check_db=true")
        assert fail_resp.status_code == 503
        assert fail_resp.json()["db"] == "unavailable"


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


def test_deterministic_offline_openapi_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://bad:bad@127.0.0.1:1/unreachable")
    first = render_openapi_json()
    second = render_openapi_json()
    assert first == second

    parsed = json.loads(first)
    assert "/healthz" in parsed["paths"]
    assert list(parsed.keys()) == sorted(parsed.keys())

    out_file = tmp_path / "openapi.json"
    write_openapi_json(out_file)
    assert out_file.read_text(encoding="utf-8") == first

    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "export_openapi.py")],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout == first

    mod_proc = subprocess.run(
        [sys.executable, "-m", "core.openapi_export"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert mod_proc.stdout == first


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


def test_mangum_lambda_handler_smoke() -> None:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    import lambda_handler
    event = {
        "version": "2.0",
        "routeKey": "GET /healthz",
        "rawPath": "/healthz",
        "rawQueryString": "",
        "headers": {"host": "auth.stephenmccray.com", "x-request-id": "lambda-smoke-1"},
        "requestContext": {
            "accountId": "123456789012",
            "apiId": "api123",
            "domainName": "auth.stephenmccray.com",
            "domainPrefix": "auth",
            "http": {
                "method": "GET",
                "path": "/healthz",
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
                "userAgent": "pytest",
            },
            "requestId": "req-1",
            "routeKey": "GET /healthz",
            "stage": "$default",
            "time": "18/Dec/2026:00:00:00 +0000",
            "timeEpoch": 1797552000000,
        },
        "isBase64Encoded": False,
    }

    result = lambda_handler.handler(event, None)
    assert result["statusCode"] == 200
    assert json.loads(result["body"]) == {"status": "ok", "service": "identity-service"}
    headers_lower = {k.lower(): v for k, v in result["headers"].items()}
    assert headers_lower["x-request-id"] == "lambda-smoke-1"


def test_alembic_upgrade_head_on_temp_sqlite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "alembic_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")

    cfg = AlembicConfig(str(REPO_ROOT / "alembic.ini"))
    script_dir = ScriptDirectory.from_config(cfg)
    for rev in script_dir.walk_revisions():
        assert len(rev.revision) <= 32, f"Alembic revision ID exceeds Postgres VARCHAR(32): {rev.revision}"
    expected_head = script_dir.get_current_head()
    alembic_command.upgrade(cfg, "head")

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT version_num FROM alembic_version").fetchall()
    assert rows == [(expected_head,)]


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

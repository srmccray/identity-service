"""Blackbox frontdoor tests for core health, Lambda handler, OpenAPI, and Alembic (TASK-0001)."""

from __future__ import annotations

import json
import logging
import secrets
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from alembic import command as alembic_command
from composition.app import create_app
from composition.openapi_export import render_openapi_json, write_openapi_json
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent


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
        [sys.executable, "-m", "composition.openapi_export"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert mod_proc.stdout == first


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

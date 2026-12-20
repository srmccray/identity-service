"""Frontdoor tests for file-backed dev mailbox and local webhook auto-dispatch."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from identity_client import sign_webhook_payload

from composition.app import create_app
from core.config import Settings
from core.database import Base
from devkit.mailbox import FileEmailSender
from devkit.webhooks import normalize_dispatch_interval

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts import dev as dev_cli  # noqa: E402


@given(seconds=st.floats(min_value=0.01, max_value=120.0, allow_nan=False))
def test_property_normalize_dispatch_interval_bounds(seconds: float) -> None:
    val = normalize_dispatch_interval(seconds)
    assert 0.2 <= val <= 60.0


def test_file_mailbox_password_reset_flow_and_mail_cli(tmp_path: Path, capsys) -> None:
    db_file = tmp_path / "mail.db"
    mailbox_dir = tmp_path / ".local" / "mailbox"
    issuer = "http://localhost:8124"

    app = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            issuer=issuer,
            database_url=f"sqlite+aiosqlite:///{db_file}",
            dev_mailbox_dir=str(mailbox_dir),
        ),
        mount_portal=False,
    )
    assert isinstance(app.state.email_sender, FileEmailSender)

    async def _run() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=issuer,
        ) as cli:
            reg = await cli.post(
                "/v1/users",
                json={"email": "theo@example.com", "password": "OldPassword!123"},
            )
            assert reg.status_code == 201
            req_reset = await cli.post(
                "/v1/auth/password-reset/request",
                json={"email": "theo@example.com"},
            )
            assert req_reset.status_code == 202

            latest = await cli.get("/_dev/mailbox/latest")
            assert latest.status_code == 200
            msg = latest.json()
            assert msg["to_email"] == "theo@example.com"
            assert msg["reset_link"].startswith(f"{issuer}/reset-password?token=")

            rc = dev_cli.main(["mail", "--worktree", str(tmp_path), "--latest", "--json"])
            assert rc == 0
            cli_msg = json.loads(capsys.readouterr().out)
            assert cli_msg["reset_token"] == msg["reset_token"]

            confirm = await cli.post(
                "/v1/auth/password-reset/confirm",
                json={"token": msg["reset_token"], "new_password": "NewPassword!456"},
            )
            assert confirm.status_code == 200

            login = await cli.post(
                "/v1/auth/login",
                json={"email": "theo@example.com", "password": "NewPassword!456"},
            )
            assert login.status_code == 200
        await app.state.engine.dispose()

    asyncio.run(_run())


def test_webhook_autodispatch_and_echo_receiver(tmp_path: Path) -> None:
    db_file = tmp_path / "wh.db"
    local_dir = tmp_path / ".local"
    mailbox_dir = local_dir / "mailbox"
    admin_key = "wh-admin-key"
    issuer = "http://localhost:8125"

    app = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            issuer=issuer,
            database_url=f"sqlite+aiosqlite:///{db_file}",
            admin_api_key=admin_key,
            dev_mailbox_dir=str(mailbox_dir),
            dev_webhook_dispatch_interval_seconds=0.25,
        ),
        mount_portal=False,
    )

    async def _run() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        transport = httpx.ASGITransport(app=app)
        app.state.webhook_http_transport = transport
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=transport, base_url=issuer) as cli:
                wh_reg = await cli.post(
                    "/v1/admin/webhooks",
                    headers={"X-Admin-Key": admin_key},
                    json={
                        "url": f"{issuer}/_dev/webhooks/echo",
                        "event_types": ["user.updated"],
                    },
                )
                assert wh_reg.status_code == 201
                app.state.dev_webhook_secrets.append(wh_reg.json()["signing_secret"])

                reg = await cli.post(
                    "/v1/users",
                    json={"email": "nina@example.com", "password": "StrongPassword!123"},
                )
                assert reg.status_code == 201
                login = await cli.post(
                    "/v1/auth/login",
                    json={"email": "nina@example.com", "password": "StrongPassword!123"},
                )
                access_token = login.json()["access_token"]
                upd = await cli.post(
                    "/v1/users/me/password",
                    headers={"Authorization": f"Bearer {access_token}"},
                    json={
                        "current_password": "StrongPassword!123",
                        "new_password": "UpdatedPassword!456",
                    },
                )
                assert upd.status_code == 200

                # Wait briefly for the local auto-dispatch lifespan loop (no manual dispatch!)
                items: list[dict] = []
                for _ in range(15):
                    await asyncio.sleep(0.15)
                    deliveries = await cli.get("/_dev/webhooks/deliveries")
                    assert deliveries.status_code == 200
                    items = deliveries.json()["items"]
                    if any(
                        item.get("event_type") == "user.updated" and item.get("verified")
                        for item in items
                    ):
                        break
                assert any(
                    item.get("event_type") == "user.updated" and item.get("verified")
                    for item in items
                )

        await app.state.engine.dispose()

    asyncio.run(_run())


def test_echo_rejects_invalid_signature_and_accepts_valid(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'echo.db'}",
        ),
        mount_portal=False,
    )
    app.state.dev_webhook_secrets.append("local-echo-secret")
    client = TestClient(app)
    payload = b'{"event_id":"e1","event_type":"user.updated","occurred_at":"2026-12-20T00:00:00Z","data":{}}'
    assert client.post("/_dev/webhooks/echo", content=payload, headers={"X-Identity-Signature": "bad"}).status_code == 401
    sig = sign_webhook_payload("local-echo-secret", payload)
    ok = client.post("/_dev/webhooks/echo", content=payload, headers={"X-Identity-Signature": sig})
    assert ok.status_code == 200
    assert ok.json()["verified"] is True

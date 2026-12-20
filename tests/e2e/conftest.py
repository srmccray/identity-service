"""Fixtures for real local uvicorn + headless Chromium Playwright E2E tests (TASK-0038)."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from composition.app import create_app
from core.config import Settings
from core.database import Base

E2E_ADMIN_KEY = "e2e-admin-key"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def e2e_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """Run identity-service with the real Hosted Portal SPA on an ephemeral localhost port."""
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    db_path = tmp_path_factory.mktemp("e2e") / "e2e.db"

    rp_router = APIRouter()

    @rp_router.get("/test-rp/callback", response_class=HTMLResponse)
    async def test_rp_callback(code: str = "", state: str = "", error: str = "") -> str:
        return (
            f"<html><body><h1>RP Callback</h1>"
            f"<div id='cb-code'>{code}</div>"
            f"<div id='cb-state'>{state}</div>"
            f"<div id='cb-error'>{error}</div></body></html>"
        )

    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        admin_api_key=E2E_ADMIN_KEY,
        issuer=base_url,
        cookie_secure=False,
        cors_origins=[base_url],
    )
    app = create_app(settings=settings, mount_portal=True, routers=[rp_router])

    async def _init_db() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init_db())

    config = uvicorn.Config(app=app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            resp = httpx.get(f"{base_url}/healthz", timeout=1.0)
            if resp.status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        server.should_exit = True
        thread.join(timeout=5)
        raise RuntimeError("Timed out waiting for local E2E uvicorn server.")

    try:
        yield {"base_url": base_url, "admin_key": E2E_ADMIN_KEY, "callback_url": f"{base_url}/test-rp/callback"}
    finally:
        server.should_exit = True
        thread.join(timeout=5)


@pytest.fixture(scope="module")
def browser_instance() -> Iterator[Any]:
    """Launch headless Chromium, skipping cleanly only if browser binary is not installed."""
    sync_api = pytest.importorskip("playwright.sync_api")
    pw = sync_api.sync_playwright().start()
    try:
        browser = pw.chromium.launch(headless=True)
    except Exception as exc:
        pw.stop()
        pytest.skip(f"Playwright Chromium browser binary unavailable: {exc}")
    try:
        yield browser
    finally:
        browser.close()
        pw.stop()

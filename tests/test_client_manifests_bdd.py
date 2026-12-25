"""TASK-0086: every declarative client manifest seeds safely through the public seed CLI functions."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from hypothesis import given as hgiven
from hypothesis import strategies as st
from pytest_bdd import given, scenarios, then, when

from composition.app import create_app
from core.config import Settings
from core.database import Base

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import seed_clients  # noqa: E402

ADMIN_KEY = "test-admin-key-manifests"
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
PRODUCTION_CALLBACK = "https://weather.stephenmccray.com/api/v1/auth/callback"

scenarios("client_manifests.feature")


def fresh_service(tmp_path: Path) -> TestClient:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'manifests.db'}",
        admin_api_key=ADMIN_KEY,
        issuer="https://auth.example.test",
    )
    app = create_app(settings=settings, mount_portal=False)

    async def init() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return TestClient(app)


@given("the config/clients.local-weather.json manifest", target_fixture="desired")
def local_weather_manifest() -> list[dict[str, Any]]:
    return seed_clients.load_client_manifest(REPO_ROOT / "config" / "clients.local-weather.json")


@when("seed_clients applies it twice against a fresh identity service", target_fixture="outcome")
def apply_twice(desired: list[dict[str, Any]], tmp_path: Path) -> dict[str, Any]:
    with fresh_service(tmp_path) as tc:
        first = seed_clients.apply_client_sync(tc, desired=desired, admin_key=ADMIN_KEY, apply=True)
        second = seed_clients.apply_client_sync(
            tc, desired=desired, admin_key=ADMIN_KEY, apply=True
        )
        public = tc.get("/v1/oidc/clients/local-weather-web")
    return {"first": first, "second": second, "public": public}


@then("the first run creates local-weather-web and the second reports it unchanged")
def check_idempotent(outcome: dict[str, Any]) -> None:
    assert outcome["first"]["actions"] == [{"action": "create", "client_id": "local-weather-web"}]
    assert [a["action"] for a in outcome["second"]["actions"]] == ["unchanged"]


@then(
    'GET /v1/oidc/clients/local-weather-web lists the production callback and allowed_auth_methods ["google"]'
)
def check_registered(outcome: dict[str, Any]) -> None:
    response = outcome["public"]
    assert response.status_code == 200
    body = response.json()
    assert PRODUCTION_CALLBACK in body["redirect_uris"]
    assert body["allowed_auth_methods"] == ["google"]


@given("every config/clients.*.json manifest", target_fixture="paths")
def every_manifest() -> list[Path]:
    paths = sorted((REPO_ROOT / "config").glob("clients.*.json"))
    assert len(paths) >= 2
    return paths


@when("each is loaded through seed_clients.load_client_manifest", target_fixture="entries")
def load_all(paths: list[Path]) -> list[dict[str, Any]]:
    return [entry for path in paths for entry in seed_clients.load_client_manifest(path)]


@then("client_ids are unique across manifests and every non-loopback redirect URI uses https")
def check_safe(entries: list[dict[str, Any]]) -> None:
    ids = [e["client_id"] for e in entries]
    assert len(ids) == len(set(ids))
    for entry in entries:
        for uri in entry["redirect_uris"]:
            parts = urlsplit(uri)
            assert parts.scheme == "https" or parts.hostname in LOOPBACK, uri


uris = st.lists(
    st.sampled_from(["https://a.example/cb", " https://b.example/cb ", "http://localhost:5173/cb"]),
    min_size=1,
    max_size=5,
)


@hgiven(uris, st.sampled_from([["google"], ["GOOGLE", "google"], None]))
def test_loading_a_normalized_manifest_is_idempotent(
    redirect_uris: list[str], methods: list[str] | None
) -> None:
    entry = {
        "client_id": " demo-web ",
        "redirect_uris": redirect_uris,
        "allowed_auth_methods": methods,
    }
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "clients.demo.json"
        path.write_text(json.dumps({"clients": [entry]}), encoding="utf-8")
        once = seed_clients.load_client_manifest(path)
        path.write_text(json.dumps({"clients": once}), encoding="utf-8")
        assert seed_clients.load_client_manifest(path) == once

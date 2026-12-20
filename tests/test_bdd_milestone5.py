"""Executable pytest-bdd acceptance capstone for Milestone 5 (US-0026..US-0030)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    TokenVerificationError,
    WebhookVerificationError,
    verify_webhook_signature,
)
from identity_client.testing import LocalIssuer, sign_test_webhook
from pytest_bdd import given, scenarios, then, when

from composition.app import create_app
from composition.openapi_export import export_openapi_schema
from core.config import Settings
from core.database import Base
from devkit.keys import ensure_persistent_keyring
from devkit.sandbox import prepare_sandbox
from devkit.seeder import apply_dev_seed
from devkit.tokens import mint_dev_token

REPO_ROOT = Path(__file__).resolve().parent.parent

scenarios("milestone5.feature")


@pytest.fixture
def m5_ctx() -> dict[str, Any]:
    return {}


@given("the production app and offline OpenAPI exporter")
def given_prod_and_openapi(m5_ctx: dict[str, Any]) -> None:
    m5_ctx["prod_app"] = create_app(
        Settings(_env_file=None, app_env="production", database_url="sqlite+aiosqlite:///:memory:"),
        mount_portal=False,
    )
    m5_ctx["openapi"] = export_openapi_schema()


@when("/_dev/status and /_dev/login-as are requested")
def when_request_dev_in_prod(m5_ctx: dict[str, Any]) -> None:
    cli = TestClient(m5_ctx["prod_app"])
    m5_ctx["status_code"] = cli.get("/_dev/status").status_code
    m5_ctx["login_code"] = cli.get("/_dev/login-as", params={"user": "owner"}).status_code


@then("both return 404 and OpenAPI lists zero dev routes")
def then_404_and_no_openapi(m5_ctx: dict[str, Any]) -> None:
    assert m5_ctx["status_code"] == 404
    assert m5_ctx["login_code"] == 404
    assert not any(p.startswith("/_dev") for p in m5_ctx["openapi"]["paths"])


@then("local mode refuses startup when AWS_LAMBDA_FUNCTION_NAME is set")
def then_lambda_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "identity-prod")
    with pytest.raises(RuntimeError, match="AWS_LAMBDA_FUNCTION_NAME"):
        create_app(Settings(_env_file=None, app_env="local"))


@given("two isolated worktree directories prepared with devkit")
def given_two_worktrees(m5_ctx: dict[str, Any], tmp_path: Path) -> None:
    wt_a = tmp_path / "wt-a"
    wt_b = tmp_path / "wt-b"
    wt_a.mkdir()
    wt_b.mkdir()
    state_a, env_a = prepare_sandbox(wt_a, db_mode="sqlite", provision_db=False)
    state_b, _ = prepare_sandbox(wt_b, db_mode="sqlite", provision_db=False)
    m5_ctx["wt_a"] = wt_a
    m5_ctx["state_a"] = state_a
    m5_ctx["state_b"] = state_b
    m5_ctx["env_a"] = env_a


@when("a token is minted before reload and verified after reload")
def when_mint_and_reload(m5_ctx: dict[str, Any]) -> None:
    env_a = m5_ctx["env_a"]
    app_before = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            issuer=env_a["ISSUER"],
            database_url="sqlite+aiosqlite:///:memory:",
            ed25519_signing_keys_json=env_a["ED25519_SIGNING_KEYS_JSON"],
        ),
        mount_portal=False,
    )
    m5_ctx["token"] = app_before.state.keyring.mint_access_token(sub="u-m5", aud="app-m5")
    reloaded, _ = ensure_persistent_keyring(
        m5_ctx["wt_a"] / ".local", issuer=m5_ctx["state_a"].issuer
    )
    m5_ctx["app_after"] = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            issuer=m5_ctx["state_a"].issuer,
            database_url="sqlite+aiosqlite:///:memory:",
        ),
        keyring=reloaded,
        mount_portal=False,
    )


@then("the token verifies against /.well-known/jwks.json and each worktree gets a distinct port and database")
def then_persisted_and_isolated(m5_ctx: dict[str, Any]) -> None:
    jwks = TestClient(m5_ctx["app_after"]).get("/.well-known/jwks.json").json()
    assert jwks["keys"][0]["kid"] == m5_ctx["state_a"].active_kid
    claims = m5_ctx["app_after"].state.keyring.verify_token(m5_ctx["token"], audience="app-m5")
    assert claims["sub"] == "u-m5"
    assert m5_ctx["state_a"].port != m5_ctx["state_b"].port
    assert m5_ctx["state_a"].database_name != m5_ctx["state_b"].database_name


@given("config/dev-seed.json applied twice through public frontdoors")
def given_seed_twice(m5_ctx: dict[str, Any], tmp_path: Path) -> None:
    issuer = "http://localhost:8150"
    local_dir = tmp_path / ".local"
    app = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            issuer=issuer,
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'seed_bdd.db'}",
            admin_api_key="bdd-admin-key",
            dev_mailbox_dir=str(local_dir / "mailbox"),
        ),
        mount_portal=False,
    )

    async def _seed() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=issuer) as cli:
            s1 = await apply_dev_seed(cli, repo_root=REPO_ROOT, local_dir=local_dir, admin_key="bdd-admin-key", base_url=issuer)
            s2 = await apply_dev_seed(cli, repo_root=REPO_ROOT, local_dir=local_dir, admin_key="bdd-admin-key", base_url=issuer)
            m5_ctx["seed_pair"] = (s1, s2)

    asyncio.run(_seed())
    m5_ctx["seed_app"] = app
    m5_ctx["seed_local"] = local_dir
    m5_ctx["seed_issuer"] = issuer


@when("a seeded user impersonates via /_dev/login-as and mints a workspace token")
def when_impersonate_and_mint(m5_ctx: dict[str, Any]) -> None:
    app = m5_ctx["seed_app"]
    creds = json.loads((m5_ctx["seed_local"] / "seed-credentials.json").read_text(encoding="utf-8"))
    owner_id = creds["users"]["owner"]["id"]
    ws_id = creds["workspaces"]["household"]["id"]

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=m5_ctx["seed_issuer"]) as cli:
            imp = await cli.get("/_dev/login-as", params={"user": "owner"})
            assert imp.status_code == 200
            minted = mint_dev_token(
                app.state.keyring,
                sub=owner_id,
                aud="movie-ranking-web",
                workspace_id=ws_id,
                ws_role="owner",
                perms=("movies:write",),
            )
            cfg = IdentityClientConfig(issuer=m5_ctx["seed_issuer"], audience="movie-ranking-web")
            principal = await JWTVerifier(cfg, jwks_client=JWKSClient(cfg, transport=transport)).verify_token(minted["access_token"])
            m5_ctx["seed_principal"] = principal
        await app.state.engine.dispose()

    asyncio.run(_run())


@then("seeding is idempotent and the minted token verifies via identity-client")
def then_seed_and_token_ok(m5_ctx: dict[str, Any]) -> None:
    s1, s2 = m5_ctx["seed_pair"]
    assert s1 == s2
    assert "movies:write" in m5_ctx["seed_principal"].perms


@given("a local app with dev_mailbox_dir, webhook auto-dispatch, and /_dev/upstream-idp")
def given_full_local_app(m5_ctx: dict[str, Any], tmp_path: Path) -> None:
    issuer = "http://localhost:8151"
    app = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            issuer=issuer,
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'full_bdd.db'}",
            admin_api_key="bdd-full-key",
            dev_mailbox_dir=str(tmp_path / ".local" / "mailbox"),
            dev_webhook_dispatch_interval_seconds=0.2,
            google_client_id="local-mock-google",
            google_client_secret="local-mock-secret",
            google_redirect_uri=f"{issuer}/v1/auth/google/callback",
            google_auth_url=f"{issuer}/_dev/upstream-idp/authorize",
            google_token_url=f"{issuer}/_dev/upstream-idp/token",
            google_tokeninfo_url=f"{issuer}/_dev/upstream-idp/tokeninfo",
        ),
        mount_portal=False,
    )
    transport = httpx.ASGITransport(app=app)
    app.state.webhook_http_transport = transport
    app.state.google_service._transport = transport
    app.state.google_service._verifier._transport = transport
    m5_ctx["full_app"] = app
    m5_ctx["full_issuer"] = issuer


@when("password reset, password change, and mock Google login execute")
def when_execute_local_journeys(m5_ctx: dict[str, Any]) -> None:
    app = m5_ctx["full_app"]
    issuer = m5_ctx["full_issuer"]

    async def _run() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        transport = httpx.ASGITransport(app=app)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=transport, base_url=issuer) as cli:
                wh = await cli.post("/v1/admin/webhooks", headers={"X-Admin-Key": "bdd-full-key"}, json={"url": f"{issuer}/_dev/webhooks/echo", "event_types": ["user.updated"]})
                app.state.dev_webhook_secrets.append(wh.json()["signing_secret"])
                await cli.post("/v1/users", json={"email": "bdd@example.com", "password": "Password123!"})
                tok = (await cli.post("/v1/auth/login", json={"email": "bdd@example.com", "password": "Password123!"})).json()["access_token"]
                await cli.post("/v1/auth/password-reset/request", json={"email": "bdd@example.com"})
                mail_msg = (await cli.get("/_dev/mailbox/latest")).json()
                res = await cli.post("/v1/auth/password-reset/confirm", json={"token": mail_msg["reset_token"], "new_password": "Password456!"})
                m5_ctx["reset_ok"] = res.status_code == 200
                await cli.post("/v1/users/me/password", headers={"Authorization": f"Bearer {tok}"}, json={"current_password": "Password456!", "new_password": "Password789!"})
                for _ in range(15):
                    await asyncio.sleep(0.15)
                    items = (await cli.get("/_dev/webhooks/deliveries")).json()["items"]
                    if any(i.get("event_type") == "user.updated" and i.get("verified") for i in items):
                        m5_ctx["webhook_ok"] = True
                        break
                g_loc = (await cli.get("/v1/auth/google/login")).json()["authorization_url"]
                idp_loc = (await cli.get(urlparse(g_loc).path + "?" + urlparse(g_loc).query, follow_redirects=False)).headers["location"]
                qs = parse_qs(urlparse(idp_loc).query)
                g_cb = await cli.get("/v1/auth/google/callback", params={"code": qs["code"][0], "state": qs["state"][0]})
                m5_ctx["google_ok"] = g_cb.status_code == 200
        await app.state.engine.dispose()

    asyncio.run(_run())


@then("the reset link works, signed user.updated arrives automatically, and Google login issues a session")
def then_local_journeys_ok(m5_ctx: dict[str, Any]) -> None:
    assert m5_ctx.get("reset_ok") is True
    assert m5_ctx.get("webhook_ok") is True
    assert m5_ctx.get("google_ok") is True


@given("an offline LocalIssuer and sign_test_webhook helper")
def given_offline_sdk(m5_ctx: dict[str, Any]) -> None:
    m5_ctx["sdk_issuer"] = LocalIssuer()


@when("tokens and webhooks are verified")
def when_verify_offline_sdk(m5_ctx: dict[str, Any]) -> None:
    iss: LocalIssuer = m5_ctx["sdk_issuer"]
    verifier = iss.verifier()
    good = iss.mint_token(sub="u-sdk", perms=("movies:write",))
    expired = iss.mint_token(sub="u-sdk", expires_in_seconds=-30)

    async def _check() -> None:
        m5_ctx["sdk_principal"] = await verifier.verify_token(good)
        with pytest.raises(TokenVerificationError):
            await verifier.verify_token(expired)

    asyncio.run(_check())
    body, hdrs = sign_test_webhook("sec", "user.deleted", {"user_id": "u-sdk"})
    m5_ctx["wh_event"] = verify_webhook_signature("sec", body, hdrs["X-Identity-Signature"])
    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature("sec", body + b"!", hdrs["X-Identity-Signature"])


@then("valid tokens and signatures succeed while expired or tampered inputs are rejected")
def then_offline_sdk_ok(m5_ctx: dict[str, Any]) -> None:
    assert m5_ctx["sdk_principal"].sub == "u-sdk"
    assert m5_ctx["wh_event"].event_type == "user.deleted"

"""Frontdoor and Hypothesis tests for configurable Google endpoints and mock IdP (TASK-0073)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from authn.google_helpers import (
    GOOGLE_AUTH_URL,
    GOOGLE_TOKEN_URL,
    GOOGLE_TOKENINFO_URL,
    resolve_google_endpoints,
)
from composition.app import create_app
from core.config import Settings
from core.database import Base


@given(app_env=st.sampled_from(["local", "test", "staging", "production"]))
def test_property_default_settings_preserve_prod_google_urls(app_env: str) -> None:
    s = Settings(_env_file=None, app_env=app_env)
    auth_u, tok_u, info_u = resolve_google_endpoints(s)
    assert auth_u == GOOGLE_AUTH_URL
    assert tok_u == GOOGLE_TOKEN_URL
    assert info_u == GOOGLE_TOKENINFO_URL


def test_mock_idp_absent_in_production() -> None:
    prod_app = create_app(
        Settings(_env_file=None, app_env="production", database_url="sqlite+aiosqlite:///:memory:"),
        mount_portal=False,
    )
    assert (
        TestClient(prod_app)
        .get("/_dev/upstream-idp/.well-known/openid-configuration")
        .status_code
        == 404
    )


def test_offline_google_login_and_workspace_federation_via_mock_idp(tmp_path: Path) -> None:
    issuer = "http://localhost:8126"
    app = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            issuer=issuer,
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'idp.db'}",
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
    app.state.google_service._transport = transport
    app.state.google_service._verifier._transport = transport
    app.state.federation_service._transport = transport

    async def _run() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with httpx.AsyncClient(transport=transport, base_url=issuer) as cli:
            # 1. Offline Google Sign-In
            g_start = await cli.get("/v1/auth/google/login")
            assert g_start.status_code == 200
            auth_loc = g_start.json()["authorization_url"]
            assert auth_loc.startswith(f"{issuer}/_dev/upstream-idp/authorize")
            auth_path = urlparse(auth_loc).path + "?" + urlparse(auth_loc).query

            idp_redir = await cli.get(auth_path, follow_redirects=False)
            assert idp_redir.status_code == 302
            cb_loc = idp_redir.headers["location"]
            cb_qs = parse_qs(urlparse(cb_loc).query)

            g_cb = await cli.get(
                "/v1/auth/google/callback",
                params={"code": cb_qs["code"][0], "state": cb_qs["state"][0]},
            )
            assert g_cb.status_code == 200
            body = g_cb.json()
            assert body["user"]["email"] == "mock.user@example.com"
            assert body["access_token"]

            # 2. Offline Workspace Enterprise OIDC Federation
            owner_headers = {"Authorization": f"Bearer {body['access_token']}"}
            ws = await cli.post(
                "/v1/workspaces",
                headers=owner_headers,
                json={"name": "Acme Corp", "slug": "acme"},
            )
            assert ws.status_code == 201
            ws_id = ws.json()["id"]

            prov = await cli.post(
                f"/v1/workspaces/{ws_id}/federation/oidc",
                headers=owner_headers,
                json={
                    "name": "Local Mock Corp IdP",
                    "issuer_url": f"{issuer}/_dev/upstream-idp",
                    "client_id": "fed-client-1",
                    "client_secret": "fed-secret-1",
                    "default_role": "editor",
                    "allowed_domains": ["example.com"],
                },
            )
            assert prov.status_code == 201
            prov_id = prov.json()["id"]

            f_start = await cli.get(
                f"/v1/workspaces/{ws_id}/federation/oidc/{prov_id}/login",
                headers=owner_headers,
            )
            assert f_start.status_code == 200
            f_auth_url = f_start.json()["authorization_url"]
            f_path = urlparse(f_auth_url).path + "?" + urlparse(f_auth_url).query + "&email=fed.member@example.com"
            f_idp = await cli.get(f_path, follow_redirects=False)
            assert f_idp.status_code == 302
            f_qs = parse_qs(urlparse(f_idp.headers["location"]).query)
            f_cb = await cli.get(
                f"/v1/workspaces/{ws_id}/federation/oidc/{prov_id}/callback",
                params={"code": f_qs["code"][0], "state": f_qs["state"][0]},
            )
            assert f_cb.status_code == 200
            assert f_cb.json()["email"] == "fed.member@example.com"
            assert f_cb.json()["role"] == "editor"

        await app.state.engine.dispose()

    asyncio.run(_run())

"""Executable pytest-bdd scenarios for US-0009 M2M API keys and workspace OIDC federation."""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from alembic import command
from authn.keyring import Ed25519Keyring
from composition.app import create_app
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent
UPSTREAM_ISSUER = "https://sso.partner.example"
scenarios("m2m_federation.feature")


@pytest.fixture
def m2m_ctx(tmp_path: Path) -> Iterator[dict[str, Any]]:
    db_file = tmp_path / "bdd_m2m.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    upstream_key = Ed25519PrivateKey.generate()
    jwk = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(upstream_key.public_key()))
    jwk.update({"kid": "partner-1", "use": "sig", "alg": "EdDSA"})
    nonce_box = {"nonce": ""}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/.well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": UPSTREAM_ISSUER,
                    "authorization_endpoint": f"{UPSTREAM_ISSUER}/auth",
                    "token_endpoint": f"{UPSTREAM_ISSUER}/token",
                    "jwks_uri": f"{UPSTREAM_ISSUER}/jwks",
                },
            )
        if req.url.path == "/jwks":
            return httpx.Response(200, json={"keys": [jwk]})
        if req.url.path == "/token":
            now = int(time.time())
            tok = jwt.encode(
                {
                    "iss": UPSTREAM_ISSUER,
                    "sub": "partner-u1",
                    "aud": "partner-client",
                    "email": "bob@partner.example",
                    "email_verified": True,
                    "nonce": nonce_box["nonce"],
                    "iat": now,
                    "exp": now + 300,
                },
                upstream_key,
                algorithm="EdDSA",
                headers={"kid": "partner-1"},
            )
            return httpx.Response(200, json={"id_token": tok})
        return httpx.Response(404)

    app = create_app(
        settings=Settings(_env_file=None, database_url=db_url, issuer="https://auth.example.test"),
        keyring=Ed25519Keyring.generate(issuer="https://auth.example.test"),
        federation_http_transport=httpx.MockTransport(handler),
    )
    with TestClient(app) as client:
        yield {"client": client, "nonce_box": nonce_box}


def _login(client: TestClient, email: str) -> dict[str, str]:
    pw = f"Secret-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": email, "password": pw}).status_code == 201
    tok = client.post("/v1/auth/login", json={"email": email, "password": pw}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


@given('Priya creates a service account for "movie-ranking-importer" with scope "movies:import"')
def given_sa(m2m_ctx: dict[str, Any]) -> None:
    headers = _login(m2m_ctx["client"], "priya@example.com")
    sa = m2m_ctx["client"].post(
        "/v1/service-accounts",
        headers=headers,
        json={"name": "movie-ranking-importer", "allowed_scopes": ["movies:import"]},
    ).json()
    m2m_ctx.update({"headers": headers, "sa_id": sa["id"]})


@when('Priya calls POST "/v1/service-accounts/{id}/api-keys"')
def when_create_key(m2m_ctx: dict[str, Any]) -> None:
    m2m_ctx["key_resp"] = m2m_ctx["client"].post(
        f"/v1/service-accounts/{m2m_ctx['sa_id']}/api-keys",
        headers=m2m_ctx["headers"],
        json={"label": "default"},
    )


@then("the response status is 201 returning the secret API key once")
def then_key_returned_once(m2m_ctx: dict[str, Any]) -> None:
    assert m2m_ctx["key_resp"].status_code == 201
    data = m2m_ctx["key_resp"].json()
    assert data["api_key"].startswith("ids_live_")
    m2m_ctx.update({"raw_key": data["api_key"], "key_id": data["id"]})


@then('revoking the key via DELETE "/v1/service-accounts/{id}/api-keys/{key_id}" causes subsequent token exchanges with that key to return 401 Unauthorized')
def then_revoked_401(m2m_ctx: dict[str, Any]) -> None:
    client: TestClient = m2m_ctx["client"]
    assert client.delete(
        f"/v1/service-accounts/{m2m_ctx['sa_id']}/api-keys/{m2m_ctx['key_id']}",
        headers=m2m_ctx["headers"],
    ).status_code == 204
    assert client.post(
        "/v1/auth/m2m/token",
        json={"api_key": m2m_ctx["raw_key"], "scope": "movies:import"},
    ).status_code == 401


@given('a workspace configures an upstream OIDC provider at POST "/v1/workspaces/{workspace_id}/federation/oidc"')
def given_fed_ws(m2m_ctx: dict[str, Any]) -> None:
    client: TestClient = m2m_ctx["client"]
    headers = _login(client, "lead@partner.example")
    ws_id = client.post(
        "/v1/workspaces",
        headers=headers,
        json={"name": "Partner Org", "slug": "partner-org"},
    ).json()["id"]
    pid = client.post(
        f"/v1/workspaces/{ws_id}/federation/oidc",
        headers=headers,
        json={
            "name": "Partner SSO",
            "issuer_url": UPSTREAM_ISSUER,
            "client_id": "partner-client",
            "client_secret": secrets.token_urlsafe(12),
            "default_role": "editor",
            "allowed_domains": ["partner.example"],
        },
    ).json()["id"]
    m2m_ctx.update({"ws_id": ws_id, "pid": pid})


@when("a user completes the upstream OIDC Authorization Code callback with a verified ID token")
def when_fed_callback(m2m_ctx: dict[str, Any]) -> None:
    client: TestClient = m2m_ctx["client"]
    start = client.get(f"/v1/workspaces/{m2m_ctx['ws_id']}/federation/oidc/{m2m_ctx['pid']}/login").json()
    m2m_ctx["nonce_box"]["nonce"] = parse_qs(urlparse(start["authorization_url"]).query)["nonce"][0]
    m2m_ctx["cb_resp"] = client.get(
        f"/v1/workspaces/{m2m_ctx['ws_id']}/federation/oidc/{m2m_ctx['pid']}/callback",
        params={"code": "ok-code", "state": start["state"]},
    )


@then("the user is authenticated and mapped into the workspace membership cleanly")
def then_fed_member_mapped(m2m_ctx: dict[str, Any]) -> None:
    resp = m2m_ctx["cb_resp"]
    assert resp.status_code == 200
    assert resp.json()["email"] == "bob@partner.example"
    assert resp.json()["role"] == "editor"

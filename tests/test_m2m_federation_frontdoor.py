"""Blackbox frontdoor tests for M2M service accounts, API keys, and workspace OIDC federation."""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from alembic import command
from authn.keyring import Ed25519Keyring
from composition.app import create_app
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent
UPSTREAM_ISSUER = "https://idp.acme.example"


@pytest.fixture
def m2m_fed_env(tmp_path: Path) -> Iterator[tuple[TestClient, Ed25519Keyring, dict[str, str]]]:
    db_file = tmp_path / "m2m_fed.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    upstream_key = Ed25519PrivateKey.generate()
    upstream_jwk = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(upstream_key.public_key()))
    upstream_jwk.update({"kid": "acme-1", "use": "sig", "alg": "EdDSA"})
    state_holder: dict[str, str] = {"nonce": "", "email": "alice@acme.com", "sub": "acme-sub-1"}

    def upstream_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": UPSTREAM_ISSUER,
                    "authorization_endpoint": f"{UPSTREAM_ISSUER}/authorize",
                    "token_endpoint": f"{UPSTREAM_ISSUER}/token",
                    "jwks_uri": f"{UPSTREAM_ISSUER}/jwks",
                },
            )
        if request.url.path == "/jwks":
            return httpx.Response(200, json={"keys": [upstream_jwk]})
        if request.url.path == "/token":
            now = int(time.time())
            id_token = jwt.encode(
                {
                    "iss": UPSTREAM_ISSUER,
                    "sub": state_holder["sub"],
                    "aud": "acme-client",
                    "email": state_holder["email"],
                    "email_verified": True,
                    "nonce": state_holder["nonce"],
                    "iat": now,
                    "exp": now + 300,
                },
                upstream_key,
                algorithm="EdDSA",
                headers={"kid": "acme-1"},
            )
            return httpx.Response(200, json={"id_token": id_token, "access_token": "up-tok"})
        return httpx.Response(404)

    keyring = Ed25519Keyring.generate(issuer="https://auth.example.test")
    app = create_app(
        settings=Settings(_env_file=None, database_url=db_url, issuer="https://auth.example.test"),
        keyring=keyring,
        federation_http_transport=httpx.MockTransport(upstream_handler),
    )
    with TestClient(app) as client:
        yield client, keyring, state_holder


def _register_login(client: TestClient, email: str) -> str:
    pw = f"Secret-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": email, "password": pw}).status_code == 201
    return str(client.post("/v1/auth/login", json={"email": email, "password": pw}).json()["access_token"])


def test_m2m_api_key_scoping_client_credentials_and_revocation(
    m2m_fed_env: tuple[TestClient, Ed25519Keyring, dict[str, str]],
) -> None:
    client, keyring, _ = m2m_fed_env
    tok = _register_login(client, "priya@example.com")
    headers = {"Authorization": f"Bearer {tok}"}

    sa = client.post(
        "/v1/service-accounts",
        headers=headers,
        json={
            "name": "movie-ranking-importer",
            "allowed_scopes": ["movies:import"],
            "allowed_audiences": ["movie-ranking-api"],
        },
    )
    assert sa.status_code == 201
    sa_id = sa.json()["id"]

    key_res = client.post(
        f"/v1/service-accounts/{sa_id}/api-keys",
        headers=headers,
        json={"label": "ci-key"},
    )
    assert key_res.status_code == 201
    raw_key = key_res.json()["api_key"]
    key_id = key_res.json()["id"]
    assert raw_key.startswith("ids_live_")

    # GET never returns raw api_key
    listed = client.get(f"/v1/service-accounts/{sa_id}/api-keys", headers=headers).json()["items"]
    assert "api_key" not in listed[0]

    # Disallowed scope rejected with 400
    bad_scope = client.post(
        "/v1/auth/m2m/token",
        json={"api_key": raw_key, "scope": "admin:nuke", "audience": "movie-ranking-api"},
    )
    assert bad_scope.status_code == 400

    # Valid exchange via /v1/auth/m2m/token and /oauth/token client_credentials
    ok = client.post(
        "/v1/auth/m2m/token",
        json={"api_key": raw_key, "scope": "movies:import", "audience": "movie-ranking-api"},
    )
    assert ok.status_code == 200
    claims = keyring.verify_token(ok.json()["access_token"], audience="movie-ranking-api")
    assert claims["scope"] == "movies:import"
    assert claims["amr"] == ["m2m"]

    cc = client.post(
        "/oauth/token",
        data={
            "grant_type": "client_credentials",
            "client_id": "movie-ranking-api",
            "client_secret": raw_key,
            "scope": "movies:import",
        },
    )
    assert cc.status_code == 200

    # Revoke key -> subsequent exchanges fail immediately with 401
    assert client.delete(f"/v1/service-accounts/{sa_id}/api-keys/{key_id}", headers=headers).status_code == 204
    revoked = client.post(
        "/v1/auth/m2m/token",
        json={"api_key": raw_key, "scope": "movies:import", "audience": "movie-ranking-api"},
    )
    assert revoked.status_code == 401


def test_workspace_upstream_oidc_federation_and_domain_restriction(
    m2m_fed_env: tuple[TestClient, Ed25519Keyring, dict[str, str]],
) -> None:
    client, _keyring, state_holder = m2m_fed_env
    owner_tok = _register_login(client, "admin@acme.com")
    headers = {"Authorization": f"Bearer {owner_tok}"}

    ws_id = client.post(
        "/v1/workspaces",
        headers=headers,
        json={"name": "Acme Corp", "slug": "acme-corp"},
    ).json()["id"]

    prov = client.post(
        f"/v1/workspaces/{ws_id}/federation/oidc",
        headers=headers,
        json={
            "name": "Acme SSO",
            "issuer_url": UPSTREAM_ISSUER,
            "client_id": "acme-client",
            "client_secret": secrets.token_urlsafe(12),
            "default_role": "editor",
            "allowed_domains": ["acme.com"],
        },
    )
    assert prov.status_code == 201
    pid = prov.json()["id"]
    assert "client_secret" not in prov.json()

    # Spoofed domain denied with 403
    login1 = client.get(f"/v1/workspaces/{ws_id}/federation/oidc/{pid}/login").json()
    state_holder["nonce"] = parse_qs(urlparse(login1["authorization_url"]).query)["nonce"][0]
    state_holder["email"] = "mallory@evil-acme.com"
    bad_cb = client.get(
        f"/v1/workspaces/{ws_id}/federation/oidc/{pid}/callback",
        params={"code": "c1", "state": login1["state"]},
    )
    assert bad_cb.status_code == 403

    # Allowed domain succeeds and provisions workspace membership
    login2 = client.get(f"/v1/workspaces/{ws_id}/federation/oidc/{pid}/login").json()
    state_holder["nonce"] = parse_qs(urlparse(login2["authorization_url"]).query)["nonce"][0]
    state_holder["email"] = "alice@acme.com"
    ok_cb = client.get(
        f"/v1/workspaces/{ws_id}/federation/oidc/{pid}/callback",
        params={"code": "c2", "state": login2["state"]},
    )
    assert ok_cb.status_code == 200
    assert ok_cb.json()["email"] == "alice@acme.com"
    assert ok_cb.json()["role"] == "editor"

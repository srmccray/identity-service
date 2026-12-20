"""Blackbox frontdoor tests for workspace RBAC roles, policy evaluation, and workspace tokens."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient

from alembic import command
from authn.keyring import Ed25519Keyring
from composition.app import create_app
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def authz_env(tmp_path: Path) -> Iterator[tuple[TestClient, Ed25519Keyring]]:
    db_file = tmp_path / "authz.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    keyring = Ed25519Keyring.generate(issuer="https://auth.example.test")
    app = create_app(
        settings=Settings(_env_file=None, database_url=db_url),
        keyring=keyring,
    )
    with TestClient(app) as client:
        yield client, keyring


def _register_and_login(client: TestClient, email: str) -> tuple[str, str]:
    pw = f"Secret-{secrets.token_hex(6)}!"
    reg = client.post("/v1/users", json={"email": email, "password": pw})
    assert reg.status_code == 201
    tok = client.post("/v1/auth/login", json={"email": email, "password": pw}).json()["access_token"]
    return reg.json()["id"], tok


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_custom_rbac_roles_evaluation_and_workspace_token(
    authz_env: tuple[TestClient, Ed25519Keyring],
) -> None:
    client, keyring = authz_env
    _marcus_id, marcus_tok = _register_and_login(client, "marcus@example.com")
    elena_id, elena_tok = _register_and_login(client, "elena@example.com")
    outsider_id, outsider_tok = _register_and_login(client, "outsider@example.com")

    ws_a = client.post(
        "/v1/workspaces",
        headers=_auth(marcus_tok),
        json={"name": "Friday Movie Club", "slug": "friday-movie-club"},
    ).json()["id"]
    ws_b = client.post(
        "/v1/workspaces",
        headers=_auth(marcus_tok),
        json={"name": "Other Club", "slug": "other-club"},
    ).json()["id"]

    # Invite Elena into ws_a as viewer
    inv = client.post(
        f"/v1/workspaces/{ws_a}/invitations",
        headers=_auth(marcus_tok),
        json={"email": "elena@example.com", "role": "viewer"},
    ).json()["token"]
    assert client.post("/v1/workspaces/invitations/accept", headers=_auth(elena_tok), json={"token": inv}).status_code == 200

    # Create custom role "curator" in ws_a
    role_resp = client.post(
        f"/v1/workspaces/{ws_a}/roles",
        headers=_auth(marcus_tok),
        json={"name": "curator", "permissions": ["watchlist:read", "watchlist:write"]},
    )
    assert role_resp.status_code == 201
    assert role_resp.json()["permissions"] == ["watchlist:read", "watchlist:write"]

    # Assign curator to Elena
    assign = client.post(
        f"/v1/workspaces/{ws_a}/members/{elena_id}/roles",
        headers=_auth(marcus_tok),
        json={"role": "curator"},
    )
    assert assign.status_code == 200

    # Policy evaluation: allow watchlist:write, deny watchlist:delete
    allow = client.post(
        "/v1/authz/evaluate",
        headers=_auth(marcus_tok),
        json={"subject_id": elena_id, "permission": "watchlist:write", "workspace_id": ws_a},
    ).json()
    assert allow["allowed"] is True

    deny = client.post(
        "/v1/authz/evaluate",
        headers=_auth(marcus_tok),
        json={"subject_id": elena_id, "permission": "watchlist:delete", "workspace_id": ws_a},
    ).json()
    assert deny["allowed"] is False

    # Workspace disjointness: Elena has no permissions in ws_b
    cross = client.post(
        "/v1/authz/evaluate",
        headers=_auth(marcus_tok),
        json={"subject_id": elena_id, "permission": "watchlist:read", "workspace_id": ws_b},
    ).json()
    assert cross["allowed"] is False

    # Outsider cannot mint ws_a token
    assert (
        client.post(
            "/v1/auth/workspace-token",
            headers=_auth(outsider_tok),
            json={"workspace_id": ws_a, "client_id": "movie-ranking-web"},
        ).status_code
        == 403
    )

    # Elena mints workspace-scoped EdDSA token
    wt = client.post(
        "/v1/auth/workspace-token",
        headers=_auth(elena_tok),
        json={"workspace_id": ws_a, "client_id": "movie-ranking-web"},
    )
    assert wt.status_code == 200
    body = wt.json()
    assert body["ws_id"] == ws_a
    assert body["ws_role"] == "curator"
    claims = keyring.verify_token(body["access_token"], audience="movie-ranking-web")
    assert claims["ws_id"] == ws_a
    assert claims["ws_role"] == "curator"
    assert claims["perms"] == ["watchlist:read", "watchlist:write"]

    # Non-member evaluation defaults to deny
    outsider_eval = client.post(
        "/v1/authz/evaluate",
        headers=_auth(marcus_tok),
        json={"subject_id": outsider_id, "permission": "watchlist:read", "workspace_id": ws_a},
    ).json()
    assert outsider_eval["allowed"] is False

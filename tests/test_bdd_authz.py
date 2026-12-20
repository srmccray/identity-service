"""Executable pytest-bdd scenarios for US-0008 workspace RBAC roles and evaluation."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from alembic import command
from authn.keyring import Ed25519Keyring
from composition.app import create_app
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent
scenarios("authz_rbac.feature")


def _register_login(client: TestClient, email: str) -> tuple[str, str]:
    pw = f"Secret-{secrets.token_hex(6)}!"
    reg = client.post("/v1/users", json={"email": email, "password": pw})
    assert reg.status_code == 201
    tok = client.post("/v1/auth/login", json={"email": email, "password": pw}).json()["access_token"]
    return str(reg.json()["id"]), str(tok)


@pytest.fixture
def rbac_ctx(tmp_path: Path) -> Iterator[dict[str, Any]]:
    db_file = tmp_path / "bdd_authz.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    app = create_app(
        settings=Settings(_env_file=None, database_url=db_url),
        keyring=Ed25519Keyring.generate(issuer="https://auth.example.test"),
    )
    with TestClient(app) as client:
        yield {"client": client}


@given('Marcus is an "owner" of workspace "friday-movie-club"')
def given_owner_ws(rbac_ctx: dict[str, Any]) -> None:
    client: TestClient = rbac_ctx["client"]
    _, marcus_tok = _register_login(client, "marcus@example.com")
    elena_id, elena_tok = _register_login(client, "elena@example.com")
    ws = client.post(
        "/v1/workspaces",
        headers={"Authorization": f"Bearer {marcus_tok}"},
        json={"name": "Friday Movie Club", "slug": "friday-movie-club"},
    ).json()
    inv = client.post(
        f"/v1/workspaces/{ws['id']}/invitations",
        headers={"Authorization": f"Bearer {marcus_tok}"},
        json={"email": "elena@example.com", "role": "viewer"},
    ).json()["token"]
    assert client.post(
        "/v1/workspaces/invitations/accept",
        headers={"Authorization": f"Bearer {elena_tok}"},
        json={"token": inv},
    ).status_code == 200
    rbac_ctx.update({"marcus_tok": marcus_tok, "elena_id": elena_id, "ws_id": ws["id"]})


@when('Marcus creates a custom role "curator" with permissions ["watchlist:read", "watchlist:write"] via POST "/v1/workspaces/{workspace_id}/roles"')
def when_create_curator(rbac_ctx: dict[str, Any]) -> None:
    resp = rbac_ctx["client"].post(
        f"/v1/workspaces/{rbac_ctx['ws_id']}/roles",
        headers={"Authorization": f"Bearer {rbac_ctx['marcus_tok']}"},
        json={"name": "curator", "permissions": ["watchlist:read", "watchlist:write"]},
    )
    assert resp.status_code == 201


@when('assigns "curator" to Elena')
def when_assign_curator(rbac_ctx: dict[str, Any]) -> None:
    resp = rbac_ctx["client"].post(
        f"/v1/workspaces/{rbac_ctx['ws_id']}/members/{rbac_ctx['elena_id']}/roles",
        headers={"Authorization": f"Bearer {rbac_ctx['marcus_tok']}"},
        json={"role": "curator"},
    )
    assert resp.status_code == 200


@then('GET "/v1/workspaces/{workspace_id}/members" reflects Elena\'s "curator" role binding')
def then_member_reflects_curator(rbac_ctx: dict[str, Any]) -> None:
    members = rbac_ctx["client"].get(
        f"/v1/workspaces/{rbac_ctx['ws_id']}/members",
        headers={"Authorization": f"Bearer {rbac_ctx['marcus_tok']}"},
    ).json()["items"]
    assert any(m["user_id"] == rbac_ctx["elena_id"] and m["role"] == "curator" for m in members)


@given('Elena holds role "curator" with ["watchlist:read", "watchlist:write"] in "friday-movie-club"')
def given_elena_curator(rbac_ctx: dict[str, Any]) -> None:
    given_owner_ws(rbac_ctx)
    when_create_curator(rbac_ctx)
    when_assign_curator(rbac_ctx)


@when('a service calls POST "/v1/authz/evaluate" for Elena on "watchlist:write" and "watchlist:delete"')
def when_eval_write_and_delete(rbac_ctx: dict[str, Any]) -> None:
    client: TestClient = rbac_ctx["client"]
    headers = {"Authorization": f"Bearer {rbac_ctx['marcus_tok']}"}
    rbac_ctx["write_res"] = client.post(
        "/v1/authz/evaluate",
        headers=headers,
        json={
            "subject_id": rbac_ctx["elena_id"],
            "permission": "watchlist:write",
            "workspace_id": rbac_ctx["ws_id"],
        },
    ).json()
    rbac_ctx["delete_res"] = client.post(
        "/v1/authz/evaluate",
        headers=headers,
        json={
            "subject_id": rbac_ctx["elena_id"],
            "permission": "watchlist:delete",
            "workspace_id": rbac_ctx["ws_id"],
        },
    ).json()


@then('"watchlist:write" returns {"allowed": true} and "watchlist:delete" returns {"allowed": false}')
def then_eval_results(rbac_ctx: dict[str, Any]) -> None:
    assert rbac_ctx["write_res"]["allowed"] is True
    assert rbac_ctx["delete_res"]["allowed"] is False

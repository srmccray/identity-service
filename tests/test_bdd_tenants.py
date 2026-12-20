"""Executable pytest-bdd scenarios for US-0007 shared workspaces and invitations."""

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
scenarios("tenants_workspaces.feature")


def _register_login(client: TestClient, email: str) -> str:
    pw = f"Secret-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": email, "password": pw}).status_code == 201
    resp = client.post("/v1/auth/login", json={"email": email, "password": pw})
    assert resp.status_code == 200
    return str(resp.json()["access_token"])


@pytest.fixture
def ws_ctx(tmp_path: Path) -> Iterator[dict[str, Any]]:
    db_file = tmp_path / "bdd_tenants.db"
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


@given("Marcus holds a global user account")
def given_marcus(ws_ctx: dict[str, Any]) -> None:
    ws_ctx["marcus_tok"] = _register_login(ws_ctx["client"], "marcus@example.com")


@when('Marcus sends POST "/v1/workspaces" with name "Friday Movie Club" and slug "friday-movie-club"')
def when_create_ws(ws_ctx: dict[str, Any]) -> None:
    ws_ctx["ws_resp"] = ws_ctx["client"].post(
        "/v1/workspaces",
        headers={"Authorization": f"Bearer {ws_ctx['marcus_tok']}"},
        json={"name": "Friday Movie Club", "slug": "friday-movie-club"},
    )


@then('the response status is 201 and Marcus is assigned the "owner" membership')
def then_ws_created(ws_ctx: dict[str, Any]) -> None:
    assert ws_ctx["ws_resp"].status_code == 201
    assert ws_ctx["ws_resp"].json()["role"] == "owner"


@then("Marcus can still authenticate in his personal context without a workspace filter")
def then_personal_ok(ws_ctx: dict[str, Any]) -> None:
    me = ws_ctx["client"].get(
        "/v1/users/me",
        headers={"Authorization": f"Bearer {ws_ctx['marcus_tok']}"},
    )
    assert me.status_code == 200


@given('Marcus creates an invitation via POST "/v1/workspaces/{workspace_id}/invitations" for "elena@example.com" with role "editor"')
def given_invite(ws_ctx: dict[str, Any]) -> None:
    client: TestClient = ws_ctx["client"]
    ws_ctx["marcus_tok"] = _register_login(client, "marcus@example.com")
    ws_ctx["elena_tok"] = _register_login(client, "elena@example.com")
    ws = client.post(
        "/v1/workspaces",
        headers={"Authorization": f"Bearer {ws_ctx['marcus_tok']}"},
        json={"name": "Friday Movie Club", "slug": "friday-movie-club"},
    ).json()
    ws_ctx["ws_id"] = ws["id"]
    inv = client.post(
        f"/v1/workspaces/{ws['id']}/invitations",
        headers={"Authorization": f"Bearer {ws_ctx['marcus_tok']}"},
        json={"email": "elena@example.com", "role": "editor"},
    ).json()
    ws_ctx["inv_token"] = inv["token"]


@when('Elena accepts the invitation via POST "/v1/workspaces/invitations/accept" with the token')
def when_accept_invite(ws_ctx: dict[str, Any]) -> None:
    ws_ctx["accept_resp"] = ws_ctx["client"].post(
        "/v1/workspaces/invitations/accept",
        headers={"Authorization": f"Bearer {ws_ctx['elena_tok']}"},
        json={"token": ws_ctx["inv_token"]},
    )


@then('the response status is 200 and Elena appears in GET "/v1/workspaces/{workspace_id}/members" with role "editor"')
def then_elena_joined(ws_ctx: dict[str, Any]) -> None:
    assert ws_ctx["accept_resp"].status_code == 200
    members = ws_ctx["client"].get(
        f"/v1/workspaces/{ws_ctx['ws_id']}/members",
        headers={"Authorization": f"Bearer {ws_ctx['elena_tok']}"},
    ).json()["items"]
    assert any(m["email"] == "elena@example.com" and m["role"] == "editor" for m in members)


@then("replaying the consumed invitation token returns 400 Bad Request")
def then_replay_rejected(ws_ctx: dict[str, Any]) -> None:
    replay = ws_ctx["client"].post(
        "/v1/workspaces/invitations/accept",
        headers={"Authorization": f"Bearer {ws_ctx['elena_tok']}"},
        json={"token": ws_ctx["inv_token"]},
    )
    assert replay.status_code == 400


@given('a user who is not a member of workspace "friday-movie-club"')
def given_outsider(ws_ctx: dict[str, Any]) -> None:
    client: TestClient = ws_ctx["client"]
    marcus_tok = _register_login(client, "marcus@example.com")
    ws = client.post(
        "/v1/workspaces",
        headers={"Authorization": f"Bearer {marcus_tok}"},
        json={"name": "Friday Movie Club", "slug": "friday-movie-club"},
    ).json()
    ws_ctx["ws_id"] = ws["id"]
    ws_ctx["outsider_tok"] = _register_login(client, "stranger@example.com")


@when('that user requests GET "/v1/workspaces/{workspace_id}/members"')
def when_outsider_requests_members(ws_ctx: dict[str, Any]) -> None:
    ws_ctx["outsider_resp"] = ws_ctx["client"].get(
        f"/v1/workspaces/{ws_ctx['ws_id']}/members",
        headers={"Authorization": f"Bearer {ws_ctx['outsider_tok']}"},
    )


@then("the response status is 403 Forbidden with zero workspace member data exposed")
def then_outsider_denied(ws_ctx: dict[str, Any]) -> None:
    resp = ws_ctx["outsider_resp"]
    assert resp.status_code == 403
    assert "marcus@example.com" not in resp.text

"""Executable pytest-bdd scenarios for US-0004 Hosted Auth & Account Portal (TASK-0008)."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pytest_bdd import given, parsers, scenarios, then, when

from alembic import command
from authn.keyring import Ed25519Keyring
from authn.pkce import compute_s256_challenge
from composition.app import create_app
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent

scenarios("portal_sso.feature")


def _run_migrations(database_url: str) -> None:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


@pytest.fixture
def portal_bdd(tmp_path: Path) -> Iterator[dict[str, Any]]:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'bdd_portal.db'}"
    _run_migrations(db_url)
    admin_key = secrets.token_urlsafe(24)
    settings = Settings(
        _env_file=None,
        database_url=db_url,
        admin_api_key=admin_key,
        issuer="https://auth.example.test",
    )
    app = create_app(
        settings=settings,
        keyring=Ed25519Keyring.generate(issuer=settings.issuer),
        portal_dir=REPO_ROOT / "portal",
    )
    with TestClient(app) as client:
        yield {"client": client, "admin_key": admin_key}


def _register_client(
    ctx: dict[str, Any], client_id: str, display_name: str, redirect_uri: str
) -> None:
    resp = ctx["client"].post(
        "/v1/admin/clients",
        headers={"X-Admin-Key": ctx["admin_key"]},
        json={
            "client_id": client_id,
            "display_name": display_name,
            "redirect_uris": [redirect_uri],
            "accent_color": "#a855f7",
        },
    )
    assert resp.status_code == 201


def _register_and_login(ctx: dict[str, Any], email: str) -> None:
    client: TestClient = ctx["client"]
    pw = f"Portal-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": email, "password": pw}).status_code == 201
    assert client.post("/v1/auth/login", json={"email": email, "password": pw}).status_code == 200
    ctx["email"] = email
    ctx["password"] = pw


@given(
    parsers.parse(
        '"{client_id}" is registered with display_name "{display_name}" '
        'and redirect_uri "{redirect_uri}"'
    )
)
def given_branded_client(
    portal_bdd: dict[str, Any], client_id: str, display_name: str, redirect_uri: str
) -> None:
    _register_client(portal_bdd, client_id, display_name, redirect_uri)
    portal_bdd["client_id"] = client_id
    portal_bdd["display_name"] = display_name
    portal_bdd["redirect_uri"] = redirect_uri


@when(
    parsers.parse(
        'an unauthenticated user visits "/oauth/authorize" for "{client_id}" '
        "with an S256 PKCE challenge"
    )
)
def when_unauth_authorize(portal_bdd: dict[str, Any], client_id: str) -> None:
    client: TestClient = portal_bdd["client"]
    verifier = secrets.token_urlsafe(48)
    challenge = compute_s256_challenge(verifier)
    params = {
        "client_id": client_id,
        "redirect_uri": portal_bdd["redirect_uri"],
        "response_type": "code",
        "scope": "openid profile email offline_access",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "portal-state-1",
    }
    resp = client.get("/oauth/authorize", params=params, follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"].startswith("/login?")
    portal_bdd["oidc_params"] = params
    portal_bdd["verifier"] = verifier


@then(parsers.parse('the Hosted Portal renders "Sign in to {display_name}"'))
def then_portal_renders_branding(portal_bdd: dict[str, Any], display_name: str) -> None:
    client: TestClient = portal_bdd["client"]
    page = client.get("/login")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "/assets/app.js" in page.text

    branding = client.get(f"/v1/oidc/clients/{portal_bdd['client_id']}")
    assert branding.status_code == 200
    assert branding.json()["display_name"] == display_name
    assert client.get("/v1/oidc/clients/unknown-client-id").status_code == 404


@then(
    parsers.parse(
        'submitting valid credentials redirects to "{redirect_uri}" '
        'with a single-use "code" and matching "state"'
    )
)
def then_submit_creds_and_authorize(
    portal_bdd: dict[str, Any], redirect_uri: str
) -> None:
    client: TestClient = portal_bdd["client"]
    _register_and_login(portal_bdd, "portal.elena@example.com")
    resumed = client.get(
        "/oauth/authorize", params=portal_bdd["oidc_params"], follow_redirects=False
    )
    assert resumed.status_code == 302
    assert resumed.headers["location"].startswith(f"{redirect_uri}?")
    query = parse_qs(urlparse(resumed.headers["location"]).query)
    assert query["state"] == ["portal-state-1"]
    assert len(query["code"][0]) > 0


@given('Elena already holds an active httpOnly portal session cookie at "auth.stephenmccray.com"')
def given_active_portal_session(portal_bdd: dict[str, Any]) -> None:
    _register_and_login(portal_bdd, "sso.elena@example.com")
    assert "portal_session" in portal_bdd["client"].cookies
    assert "csrf_token" in portal_bdd["client"].cookies


@when(
    parsers.parse(
        'a second registered client "{client_id}" requests GET "/oauth/authorize" '
        'with "prompt=none" and S256 PKCE'
    )
)
def when_second_app_silent_sso(portal_bdd: dict[str, Any], client_id: str) -> None:
    redirect_uri = "https://watchlist.example.test/auth/callback"
    _register_client(portal_bdd, client_id, "Watchlist App", redirect_uri)
    portal_bdd["sso_redirect_uri"] = redirect_uri
    challenge = compute_s256_challenge(secrets.token_urlsafe(48))
    portal_bdd["sso_resp"] = portal_bdd["client"].get(
        "/oauth/authorize",
        params={
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "none",
            "state": "sso-st-2",
        },
        follow_redirects=False,
    )


@then(
    parsers.parse(
        '"/oauth/authorize" immediately redirects back to "{client_id}" '
        'with a valid authorization "code" without prompting for credentials'
    )
)
def then_silent_sso_code_issued(portal_bdd: dict[str, Any], client_id: str) -> None:
    resp = portal_bdd["sso_resp"]
    assert resp.status_code == 302
    assert resp.headers["location"].startswith(f"{portal_bdd['sso_redirect_uri']}?")
    query = parse_qs(urlparse(resp.headers["location"]).query)
    assert "code" in query
    assert query["state"] == ["sso-st-2"]


@given('Elena is signed into the Hosted Account Portal "/account"')
def given_signed_into_account(portal_bdd: dict[str, Any]) -> None:
    client: TestClient = portal_bdd["client"]
    assert client.get("/account").status_code == 200
    _register_and_login(portal_bdd, "account.elena@example.com")
    assert client.get("/v1/users/me/sessions").status_code == 200


@when(
    'a browser script sends POST "/v1/users/me/sessions/revoke-others" '
    'without a matching "X-CSRF-Token" header'
)
def when_revoke_without_csrf(portal_bdd: dict[str, Any]) -> None:
    portal_bdd["no_csrf_resp"] = portal_bdd["client"].post(
        "/v1/users/me/sessions/revoke-others"
    )


@then("the response status is 403 Forbidden")
def then_403_forbidden(portal_bdd: dict[str, Any]) -> None:
    assert portal_bdd["no_csrf_resp"].status_code == 403


@when('the portal sends the request with the matching "X-CSRF-Token" header')
def when_revoke_with_csrf(portal_bdd: dict[str, Any]) -> None:
    client: TestClient = portal_bdd["client"]
    csrf = client.cookies["csrf_token"]
    portal_bdd["csrf"] = csrf
    portal_bdd["with_csrf_resp"] = client.post(
        "/v1/users/me/sessions/revoke-others",
        headers={"X-CSRF-Token": csrf},
    )


@then("the response status is 200 and all other active refresh sessions are revoked")
def then_sessions_revoked_200(portal_bdd: dict[str, Any]) -> None:
    assert portal_bdd["with_csrf_resp"].status_code == 200


@then('deleting the account with matching "X-CSRF-Token" returns 204 and invalidates the portal session')
def then_delete_account_invalidates_session(portal_bdd: dict[str, Any]) -> None:
    client: TestClient = portal_bdd["client"]
    del_resp = client.delete(
        "/v1/users/me",
        headers={"X-CSRF-Token": portal_bdd["csrf"]},
    )
    assert del_resp.status_code == 204
    assert client.get("/v1/users/me").status_code == 401

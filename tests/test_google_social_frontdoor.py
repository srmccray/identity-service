"""Blackbox frontdoor tests for Google OIDC login, browser-bound linking, and safe unlinking (TASK-0007)."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient

from alembic import command
from authn.keyring import Ed25519Keyring
from authn.pkce import compute_s256_challenge
from composition.app import create_app
from core.config import Settings


def _run_migrations(database_url: str) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


def _make_google_transport(claims_by_code: dict[str, dict[str, Any]]) -> httpx.MockTransport:
    token_to_claims: dict[str, dict[str, Any]] = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            qs = parse_qs(request.content.decode("utf-8"))
            code = qs.get("code", [""])[0]
            claims = claims_by_code.get(code)
            if claims is None:
                return httpx.Response(400, json={"error": "invalid_grant"})
            id_tok = f"tok-{code}-{secrets.token_hex(4)}"
            token_to_claims[id_tok] = claims
            return httpx.Response(200, json={"id_token": id_tok, "access_token": "ga"})
        if request.url.path == "/tokeninfo":
            id_tok = request.url.params.get("id_token", "")
            claims = token_to_claims.get(id_tok)
            if claims is None:
                return httpx.Response(400, json={"error": "invalid_token"})
            return httpx.Response(200, json=claims)
        return httpx.Response(404)

    return httpx.MockTransport(_handler)


@pytest.fixture
def google_env() -> Iterator[tuple[Any, ...]]:
    raise RuntimeError("Use factory fixture below")


@pytest.fixture
def make_google_app(tmp_path: Path):
    def _build(claims_by_code: dict[str, dict[str, Any]]) -> tuple[TestClient, str, str]:
        db_url = f"sqlite+aiosqlite:///{tmp_path / f'{secrets.token_hex(4)}.db'}"
        _run_migrations(db_url)
        admin_key = secrets.token_urlsafe(24)
        g_cid = "google-client-test"
        g_secret = secrets.token_urlsafe(16)
        settings = Settings(
            database_url=db_url,
            admin_api_key=admin_key,
            issuer="https://auth.example.test",
            google_client_id=g_cid,
            google_client_secret=g_secret,
            google_redirect_uri="https://auth.example.test/v1/auth/google/callback",
        )
        keyring = Ed25519Keyring.generate(issuer=settings.issuer)
        app = create_app(
            settings=settings,
            keyring=keyring,
            google_http_transport=_make_google_transport(claims_by_code),
        )
        return TestClient(app), admin_key, g_cid

    return _build


def test_google_login_sets_cookies_without_url_tokens_and_guards_unlink(
    make_google_app,
) -> None:
    g_cid = "google-client-test"
    client, _admin, _ = make_google_app(
        {
            "code-elena": {
                "aud": g_cid,
                "sub": "g-sub-elena",
                "email": "elena.g@example.com",
                "email_verified": True,
            },
            "code-unverified": {
                "aud": g_cid,
                "sub": "g-sub-unv",
                "email": "unv@example.com",
                "email_verified": False,
            },
        }
    )
    with client:
        start = client.get("/v1/auth/google/login", params={"redirect_uri": "/account"})
        assert start.status_code == 200
        state_1 = parse_qs(urlparse(start.json()["authorization_url"]).query)["state"][0]

        cb = client.get(
            "/v1/auth/google/callback",
            params={"code": "code-elena", "state": state_1},
            follow_redirects=False,
        )
        assert cb.status_code == 302
        location = cb.headers["location"]
        assert location == "/account"
        assert "token" not in location
        assert "portal_session" in client.cookies
        csrf = client.cookies.get("csrf_token")
        assert csrf

        me = client.get("/v1/users/me")
        assert me.status_code == 200
        assert me.json()["has_password"] is False
        assert me.json()["linked_identities"][0]["provider"] == "google"

        no_csrf = client.delete("/v1/users/me/identities/google")
        assert no_csrf.status_code == 403

        blocked_unlink = client.delete(
            "/v1/users/me/identities/google",
            headers={"X-CSRF-Token": csrf},
        )
        assert blocked_unlink.status_code == 409

        new_pw = f"Backup-{secrets.token_hex(6)}!"
        set_pw = client.post(
            "/v1/users/me/password",
            headers={"X-CSRF-Token": csrf},
            json={"new_password": new_pw},
        )
        assert set_pw.status_code == 200

        ok_unlink = client.delete(
            "/v1/users/me/identities/google",
            headers={"X-CSRF-Token": csrf},
        )
        assert ok_unlink.status_code == 204
        me_after = client.get("/v1/users/me")
        assert me_after.json()["linked_identities"] == []

        start_unv = client.get("/v1/auth/google/login")
        state_unv = parse_qs(urlparse(start_unv.json()["authorization_url"]).query)["state"][0]
        cb_unv = client.get(
            "/v1/auth/google/callback",
            params={"code": "code-unverified", "state": state_unv},
        )
        assert cb_unv.status_code == 400


def test_google_link_rejects_mismatched_browser_session_and_supports_oidc_flow(
    make_google_app,
) -> None:
    g_cid = "google-client-test"
    client, admin_key, _ = make_google_app(
        {
            "code-link": {
                "aud": g_cid,
                "sub": "g-sub-link-1",
                "email": "user.one@example.com",
                "email_verified": True,
            },
            "code-oidc": {
                "aud": g_cid,
                "sub": "g-sub-oidc-1",
                "email": "oidc.g@example.com",
                "email_verified": True,
            },
        }
    )
    with client:
        pw = f"UserPass-{secrets.token_hex(6)}!"
        assert client.post("/v1/users", json={"email": "u1@example.com", "password": pw}).status_code == 201
        assert client.post("/v1/users", json={"email": "u2@example.com", "password": pw}).status_code == 201

        assert client.post("/v1/auth/login", json={"email": "u1@example.com", "password": pw}).status_code == 200
        link_init = client.get("/v1/auth/google/link", params={"redirect_uri": "/account"})
        assert link_init.status_code == 200
        link_state = parse_qs(urlparse(link_init.json()["authorization_url"]).query)["state"][0]

        attacker_client = TestClient(client.app)
        with attacker_client:
            assert attacker_client.post("/v1/auth/login", json={"email": "u2@example.com", "password": pw}).status_code == 200
            hijack_cb = attacker_client.get(
                "/v1/auth/google/callback",
                params={"code": "code-link", "state": link_state},
                follow_redirects=False,
            )
            assert hijack_cb.status_code == 302
            assert "error=session_mismatch" in hijack_cb.headers["location"]
            assert attacker_client.get("/v1/users/me").json()["linked_identities"] == []

        assert client.get("/v1/users/me").json()["linked_identities"] == []

        link_init_2 = client.get("/v1/auth/google/link", params={"redirect_uri": "/account"})
        link_state_2 = parse_qs(urlparse(link_init_2.json()["authorization_url"]).query)["state"][0]
        ok_cb = client.get(
            "/v1/auth/google/callback",
            params={"code": "code-link", "state": link_state_2},
            follow_redirects=False,
        )
        assert ok_cb.status_code == 302
        assert "linked=success" in ok_cb.headers["location"]
        assert len(client.get("/v1/users/me").json()["linked_identities"]) == 1

        app_client_id = "movie-ranking-web"
        app_cb_uri = "https://movies.example.test/auth/callback"
        assert (
            client.post(
                "/v1/admin/clients",
                headers={"X-Admin-Key": admin_key},
                json={
                    "client_id": app_client_id,
                    "display_name": "Movie Ranking",
                    "redirect_uris": [app_cb_uri],
                },
            ).status_code
            == 201
        )
        verifier = secrets.token_urlsafe(48)
        challenge = compute_s256_challenge(verifier)
        g_oidc = client.get(
            "/v1/auth/google/login",
            params={
                "client_id": app_client_id,
                "oidc_redirect_uri": app_cb_uri,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": "oidc-st",
            },
        )
        g_oidc_state = parse_qs(urlparse(g_oidc.json()["authorization_url"]).query)["state"][0]
        oidc_cb = client.get(
            "/v1/auth/google/callback",
            params={"code": "code-oidc", "state": g_oidc_state},
            follow_redirects=False,
        )
        assert oidc_cb.status_code == 302
        parsed = urlparse(oidc_cb.headers["location"])
        assert parsed.netloc == "movies.example.test"
        auth_code = parse_qs(parsed.query)["code"][0]
        tok = client.post(
            "/oauth/token",
            data={
                "grant_type": "authorization_code",
                "client_id": app_client_id,
                "code": auth_code,
                "redirect_uri": app_cb_uri,
                "code_verifier": verifier,
            },
        )
        assert tok.status_code == 200
        claims = client.app.state.keyring.verify_token(tok.json()["access_token"], audience=app_client_id)  # type: ignore[union-attr]
        assert claims["amr"] == ["google"]

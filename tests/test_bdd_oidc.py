"""Executable pytest-bdd scenarios for US-0002 (TASK-0005, TASK-0006)."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from alembic import command
from authn.keyring import Ed25519Keyring
from authn.pkce import compute_s256_challenge
from composition.app import create_app
from core.config import Settings

scenarios("oidc_sessions.feature")


def _run_migrations(database_url: str) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


@pytest.fixture
def bdd_ctx(tmp_path: Path) -> Iterator[dict[str, Any]]:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'bdd_oidc.db'}"
    _run_migrations(db_url)
    admin_key = secrets.token_urlsafe(24)
    settings = Settings(
        database_url=db_url,
        admin_api_key=admin_key,
        issuer="https://auth.example.test",
    )
    keyring = Ed25519Keyring.generate(issuer=settings.issuer)
    app = create_app(settings=settings, keyring=keyring)
    with TestClient(app) as client:
        yield {"client": client, "admin_key": admin_key, "keyring": keyring}


def _ensure_client(
    ctx: dict[str, Any], client_id: str, display_name: str, redirect_uri: str
) -> None:
    client: TestClient = ctx["client"]
    resp = client.post(
        "/v1/admin/clients",
        headers={"X-Admin-Key": ctx["admin_key"]},
        json={
            "client_id": client_id,
            "display_name": display_name,
            "redirect_uris": [redirect_uri],
        },
    )
    assert resp.status_code == 201


def _register_and_login(ctx: dict[str, Any], email: str) -> None:
    client: TestClient = ctx["client"]
    pw = f"BddPass-{secrets.token_hex(6)}!"
    assert client.post("/v1/users", json={"email": email, "password": pw}).status_code == 201
    assert client.post("/v1/auth/login", json={"email": email, "password": pw}).status_code == 200


@given('a registered OIDC client "movie-ranking-web" and an authenticated user')
def given_client_and_user(bdd_ctx: dict[str, Any]) -> None:
    redirect_uri = "https://movies.example.test/auth/callback"
    _ensure_client(bdd_ctx, "movie-ranking-web", "Movie Ranking", redirect_uri)
    _register_and_login(bdd_ctx, "bdd.oidc@example.com")
    bdd_ctx["redirect_uri"] = redirect_uri


@when("an authorization code is issued for an S256 PKCE challenge")
def when_code_issued(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    verifier = secrets.token_urlsafe(48)
    challenge = compute_s256_challenge(verifier)
    resp = client.get(
        "/oauth/authorize",
        params={
            "client_id": "movie-ranking-web",
            "redirect_uri": bdd_ctx["redirect_uri"],
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "openid profile email offline_access",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    bdd_ctx["verifier"] = verifier
    bdd_ctx["challenge"] = challenge
    bdd_ctx["code"] = parse_qs(urlparse(resp.headers["location"]).query)["code"][0]


@then("exchanging the code with a mismatched code_verifier returns 400")
def then_bad_verifier_400(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    bad = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "movie-ranking-web",
            "code": bdd_ctx["code"],
            "redirect_uri": bdd_ctx["redirect_uri"],
            "code_verifier": secrets.token_urlsafe(48),
        },
    )
    assert bad.status_code == 400


@then("exchanging a fresh code with the matching code_verifier returns 200 with EdDSA tokens")
def then_good_verifier_200(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    fresh = client.get(
        "/oauth/authorize",
        params={
            "client_id": "movie-ranking-web",
            "redirect_uri": bdd_ctx["redirect_uri"],
            "response_type": "code",
            "code_challenge": bdd_ctx["challenge"],
            "code_challenge_method": "S256",
            "scope": "openid profile email offline_access",
        },
        follow_redirects=False,
    )
    fresh_code = parse_qs(urlparse(fresh.headers["location"]).query)["code"][0]
    ok = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "movie-ranking-web",
            "code": fresh_code,
            "redirect_uri": bdd_ctx["redirect_uri"],
            "code_verifier": bdd_ctx["verifier"],
        },
    )
    assert ok.status_code == 200
    assert "access_token" in ok.json()
    assert "id_token" in ok.json()
    assert "refresh_token" in ok.json()


@given("an active OIDC refresh token RT-1")
def given_active_rt1(bdd_ctx: dict[str, Any]) -> None:
    given_client_and_user(bdd_ctx)
    when_code_issued(bdd_ctx)
    client: TestClient = bdd_ctx["client"]
    tok = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "movie-ranking-web",
            "code": bdd_ctx["code"],
            "redirect_uri": bdd_ctx["redirect_uri"],
            "code_verifier": bdd_ctx["verifier"],
        },
    )
    assert tok.status_code == 200
    bdd_ctx["rt_1"] = tok.json()["refresh_token"]


@when("the client rotates RT-1 to RT-2 and an attacker replays RT-1")
def when_rotate_and_replay(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    rot = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": "movie-ranking-web",
            "refresh_token": bdd_ctx["rt_1"],
        },
    )
    assert rot.status_code == 200
    bdd_ctx["rt_2"] = rot.json()["refresh_token"]
    bdd_ctx["replay_resp"] = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": "movie-ranking-web",
            "refresh_token": bdd_ctx["rt_1"],
        },
    )


@then("replaying RT-1 returns 401 and subsequent use of RT-2 also returns 401")
def then_both_401(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    assert bdd_ctx["replay_resp"].status_code == 401
    rt2_resp = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": "movie-ranking-web",
            "refresh_token": bdd_ctx["rt_2"],
        },
    )
    assert rt2_resp.status_code == 401


@given('an active Ed25519 signing key with a configured "kid"')
def given_active_keyring(bdd_ctx: dict[str, Any]) -> None:
    keyring: Ed25519Keyring = bdd_ctx["keyring"]
    assert keyring.active_kid


@when('a client requests GET "/.well-known/openid-configuration" and GET "/.well-known/jwks.json"')
def when_request_well_known(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    bdd_ctx["oidc_config_resp"] = client.get("/.well-known/openid-configuration")
    bdd_ctx["jwks_resp"] = client.get("/.well-known/jwks.json")


@then("both responses return status 200 with public Cache-Control headers")
def then_both_200_public_cache(bdd_ctx: dict[str, Any]) -> None:
    cfg = bdd_ctx["oidc_config_resp"]
    jwks = bdd_ctx["jwks_resp"]
    assert cfg.status_code == 200
    assert jwks.status_code == 200
    assert "public" in cfg.headers.get("cache-control", "")
    assert "public" in jwks.headers.get("cache-control", "")
    meta = cfg.json()
    assert "EdDSA" in meta["id_token_signing_alg_values_supported"]
    assert "S256" in meta["code_challenge_methods_supported"]
    assert meta["jwks_uri"].endswith("/.well-known/jwks.json")


@then('"/.well-known/jwks.json" contains the OKP Ed25519 public key matching the active "kid" without private key material')
def then_jwks_okp_no_private(bdd_ctx: dict[str, Any]) -> None:
    keyring: Ed25519Keyring = bdd_ctx["keyring"]
    keys = bdd_ctx["jwks_resp"].json()["keys"]
    active = [k for k in keys if k.get("kid") == keyring.active_kid]
    assert len(active) == 1
    jwk = active[0]
    assert jwk["kty"] == "OKP"
    assert jwk["crv"] == "Ed25519"
    assert "x" in jwk
    assert "d" not in jwk

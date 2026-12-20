"""Frontdoor and Hypothesis tests for dev seed, impersonation, and dev tokens."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from identity_client import IdentityClientConfig, JWKSClient, JWTVerifier

from authn.pkce import compute_s256_challenge
from composition.app import create_app
from core.config import Settings
from core.database import Base
from devkit.seed_model import (
    DevSeedSpec,
    SeedUser,
    dump_dev_seed_json,
    load_dev_seed_spec,
    parse_dev_seed_json,
)
from devkit.seeder import apply_dev_seed
from devkit.tokens import MAX_DEV_TOKEN_TTL_SECONDS, clamp_dev_ttl, mint_dev_token

_REPO_ROOT = Path(__file__).resolve().parent.parent


@given(
    alias=st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=2, max_size=10),
    ttl=st.integers(min_value=1, max_value=200000),
)
def test_property_seed_round_trip_and_ttl_clamp(alias: str, ttl: int) -> None:
    spec = DevSeedSpec(users=[SeedUser(alias=alias, email=f"{alias}@example.com")])
    reparsed = parse_dev_seed_json(dump_dev_seed_json(spec))
    assert reparsed == spec

    clamped = clamp_dev_ttl(ttl)
    assert 1 <= clamped <= MAX_DEV_TOKEN_TTL_SECONDS


def test_config_dev_seed_parses_and_rejects_unknown_fields() -> None:
    spec = load_dev_seed_spec(_REPO_ROOT / "config" / "dev-seed.json")
    assert len(spec.users) == 3
    assert spec.workspaces[0].slug == "household"
    with pytest.raises(Exception):
        parse_dev_seed_json('{"unknown_key": true}')


def test_idempotent_seeding_impersonation_pkce_and_dev_token(tmp_path: Path) -> None:
    db_file = tmp_path / "seed.db"
    local_dir = tmp_path / ".local"
    mailbox_dir = local_dir / "mailbox"
    admin_key = "test-admin-key-value"
    issuer = "http://localhost:8123"

    app = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            issuer=issuer,
            database_url=f"sqlite+aiosqlite:///{db_file}",
            admin_api_key=admin_key,
            dev_mailbox_dir=str(mailbox_dir),
        ),
        mount_portal=False,
    )

    async def _run() -> None:
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=issuer) as cli:
            first = await apply_dev_seed(
                cli,
                repo_root=_REPO_ROOT,
                local_dir=local_dir,
                admin_key=admin_key,
                base_url=issuer,
            )
            second = await apply_dev_seed(
                cli,
                repo_root=_REPO_ROOT,
                local_dir=local_dir,
                admin_key=admin_key,
                base_url=issuer,
            )
            assert first["seeded"] is True
            assert second == first

            creds = json.loads((local_dir / "seed-credentials.json").read_text(encoding="utf-8"))
            owner_id = creds["users"]["owner"]["id"]
            ws_id = creds["workspaces"]["household"]["id"]

            # Impersonate via /_dev/login-as and complete OIDC S256 PKCE without password
            imp = await cli.get("/_dev/login-as", params={"user": "owner"})
            assert imp.status_code == 200
            verifier_str = "v" * 48
            challenge = compute_s256_challenge(verifier_str)
            auth = await cli.get(
                "/oauth/authorize",
                params={
                    "client_id": "movie-ranking-web",
                    "redirect_uri": "http://localhost:8000/auth/callback",
                    "response_type": "code",
                    "scope": "openid profile email",
                    "state": "st-imp-1",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                },
                follow_redirects=False,
            )
            assert auth.status_code == 302
            code = parse_qs(urlparse(auth.headers["location"]).query)["code"][0]
            tok_resp = await cli.post(
                "/oauth/token",
                data={
                    "grant_type": "authorization_code",
                    "client_id": "movie-ranking-web",
                    "code": code,
                    "redirect_uri": "http://localhost:8000/auth/callback",
                    "code_verifier": verifier_str,
                },
            )
            assert tok_resp.status_code == 200

            # Mint workspace-scoped dev token and verify via identity_client JWTVerifier
            minted = mint_dev_token(
                app.state.keyring,
                sub=owner_id,
                aud="movie-ranking-web",
                email="alice@example.com",
                workspace_id=ws_id,
                ws_role="owner",
                perms=("movies:write",),
            )
            cfg = IdentityClientConfig(issuer=issuer, audience="movie-ranking-web")
            jwks_cli = JWKSClient(cfg, transport=transport)
            principal = await JWTVerifier(cfg, jwks_client=jwks_cli).verify_token(
                minted["access_token"]
            )
            assert principal.sub == owner_id
            assert principal.ws_id == ws_id
            assert "movies:write" in principal.perms

        await app.state.engine.dispose()

    asyncio.run(_run())


def test_login_as_returns_404_in_production() -> None:
    prod_app = create_app(
        Settings(_env_file=None, app_env="production", database_url="sqlite+aiosqlite:///:memory:"),
        mount_portal=False,
    )
    assert TestClient(prod_app).get("/_dev/login-as", params={"user": "owner"}).status_code == 404

"""Fast pure property and unit tests for devkit domain modules (mutmut target)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from identity_client import sign_webhook_payload

from authn.keyring import Ed25519Keyring
from devkit.seed_model import (
    DevSeedSpec,
    SeedServiceAccount,
    SeedUser,
    SeedWorkspace,
    dump_dev_seed_json,
    load_client_manifest_entries,
    parse_dev_seed_json,
    plan_client_sync,
)
from devkit.tokens import (
    MAX_DEV_TOKEN_TTL_SECONDS,
    clamp_dev_ttl,
    load_seed_credentials,
    mint_dev_token,
    resolve_user_seed_record,
)
from devkit.webhooks import normalize_dispatch_interval, verify_against_any_secret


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
    if ttl > MAX_DEV_TOKEN_TTL_SECONDS:
        assert clamped == MAX_DEV_TOKEN_TTL_SECONDS
    else:
        assert clamped == ttl


def test_seed_model_validation_and_client_sync(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Duplicate user alias"):
        DevSeedSpec(
            users=[
                SeedUser(alias="a", email="a@example.com"),
                SeedUser(alias="a", email="b@example.com"),
            ]
        )
    with pytest.raises(ValueError, match="Duplicate user email"):
        DevSeedSpec(
            users=[
                SeedUser(alias="a", email="A@example.com"),
                SeedUser(alias="b", email="a@example.com"),
            ]
        )
    with pytest.raises(ValueError, match="Duplicate workspace slug"):
        DevSeedSpec(
            workspaces=[
                SeedWorkspace(slug="ws", name="W1", owner_alias="a"),
                SeedWorkspace(slug="ws", name="W2", owner_alias="a"),
            ]
        )
    with pytest.raises(ValueError, match="Duplicate service account"):
        DevSeedSpec(
            service_accounts=[
                SeedServiceAccount(name="sa", owner_alias="a", allowed_scopes=["read"]),
                SeedServiceAccount(name="sa", owner_alias="a", allowed_scopes=["read"]),
            ]
        )

    manifest = tmp_path / "clients.json"
    manifest.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "client_id": "app-1",
                        "display_name": "App One",
                        "redirect_uris": ["http://localhost:3000/cb"],
                        "accent_color": "#AABBCC",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    desired = load_client_manifest_entries(manifest)
    assert desired[0]["accent_color"] == "#aabbcc"
    create_plan = plan_client_sync(desired, [])
    assert create_plan[0]["action"] == "create"
    assert plan_client_sync(desired, [desired[0]]) == []
    updated = [{**desired[0], "display_name": "App Two"}]
    update_plan = plan_client_sync(updated, [desired[0]])
    assert update_plan[0]["action"] == "update"
    assert update_plan[0]["payload"] == {"display_name": "App Two"}


def test_tokens_helpers_and_mint_claims(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=">= 1"):
        clamp_dev_ttl(0)
    assert clamp_dev_ttl(1) == 1
    assert clamp_dev_ttl(MAX_DEV_TOKEN_TTL_SECONDS + 5) == MAX_DEV_TOKEN_TTL_SECONDS

    assert load_seed_credentials(tmp_path) == {}
    creds_path = tmp_path / "seed-credentials.json"
    creds_path.write_text(
        json.dumps({"users": {"owner": {"id": "u-1", "email": "Alice@Example.com"}}}),
        encoding="utf-8",
    )
    creds = load_seed_credentials(tmp_path)
    assert resolve_user_seed_record(creds, "owner") == {"id": "u-1", "email": "Alice@Example.com"}
    assert resolve_user_seed_record(creds, "alice@example.com") == {
        "id": "u-1",
        "email": "Alice@Example.com",
    }
    assert resolve_user_seed_record(creds, "missing") is None

    ring = Ed25519Keyring.generate(issuer="http://localhost:8100", kid="dev-1")
    minted = mint_dev_token(
        ring,
        sub="u-1",
        aud="app-1",
        email="alice@example.com",
        workspace_id="ws-1",
        ws_role="owner",
        perms=("Movies:Write",),
        ttl_seconds=120,
    )
    assert minted["token_type"] == "Bearer"
    assert minted["expires_in"] == 120
    assert minted["perms"] == ["movies:write"]
    claims = ring.verify_token(minted["access_token"], audience="app-1")
    assert claims["sub"] == "u-1"
    assert claims["ws_id"] == "ws-1"


def test_webhook_pure_helpers() -> None:
    with pytest.raises(ValueError, match="positive"):
        normalize_dispatch_interval(0.0)
    assert normalize_dispatch_interval(0.01) == 0.2
    assert normalize_dispatch_interval(120.0) == 60.0

    payload = (
        b'{"event_id":"e1","event_type":"user.updated",'
        b'"occurred_at":"2026-12-20T00:00:00Z","data":{"user_id":"u1"}}'
    )
    sig = sign_webhook_payload("sec-1", payload)
    ok, res = verify_against_any_secret(["", "wrong", "sec-1"], payload, sig)
    assert ok is True
    assert res["event_type"] == "user.updated"

    bad_ok, bad_res = verify_against_any_secret(["wrong"], payload, sig)
    assert bad_ok is False
    assert bad_res["verified"] is False

"""Unit and Hypothesis property tests for identity_client.site_gate."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st
from identity_client import build_site_key_ring_source
from identity_client.bff_session import b64url_encode
from identity_client.site_gate import (
    ReloadingKeyRing,
    SiteKeyRing,
    mint_site_token,
    verify_site_token,
)


def test_site_key_ring_validation_rotation_and_retirement() -> None:
    t0 = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
    ring = SiteKeyRing.generate(t0)
    assert ring.active in ring.keys
    assert ring.keys[ring.active] not in repr(ring)

    parsed = SiteKeyRing.parse(ring.dump())
    assert parsed == ring

    t1 = t0 + timedelta(hours=2)
    rotated = ring.rotated(t1)
    assert rotated.active != ring.active
    assert set(ring.keys).issubset(rotated.keys)

    # Not old enough yet -> keeps prior key
    kept = rotated.retired(t1 + timedelta(hours=1), older_than=timedelta(hours=13))
    assert len(kept.keys) == 2

    # Past cutoff -> drops old inactive key, keeps active
    retired = rotated.retired(t0 + timedelta(hours=14), older_than=timedelta(hours=13))
    assert list(retired.keys) == [rotated.active]

    with pytest.raises(ValueError):
        SiteKeyRing(active="k1", keys={})
    with pytest.raises(ValueError):
        SiteKeyRing(active="missing", keys={"k1": "sec"})
    with pytest.raises(ValueError):
        SiteKeyRing(active="bad kid!", keys={"bad kid!": "sec"})
    with pytest.raises(ValueError):
        SiteKeyRing.parse("not-json")


def test_mint_and_verify_site_token_edge_cases() -> None:
    t0 = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    ring = SiteKeyRing(active="k1", keys={"k1": "super-secret-edge-key"})
    now_ts = int(t0.timestamp())
    token = mint_site_token(ring, now_ts=now_ts, ttl_seconds=600)

    assert verify_site_token(token, ring, now_ts=now_ts) is True
    assert verify_site_token(token, ring, now_ts=now_ts + 599) is True
    assert verify_site_token(token, ring, now_ts=now_ts + 600) is False
    assert verify_site_token("not.a.jwt.with.four", ring, now_ts=now_ts) is False
    assert verify_site_token("bad!part.e30.sig", ring, now_ts=now_ts) is False

    wrong_alg = (
        f"{b64url_encode(json.dumps({'alg': 'RS256', 'kid': 'k1'}).encode())}"
        f".{b64url_encode(json.dumps({'exp': now_ts + 600}).encode())}.sig"
    )
    assert verify_site_token(wrong_alg, ring, now_ts=now_ts) is False

    tampered_sig = token[:-1] + ("A" if token[-1] != "A" else "B")
    assert verify_site_token(tampered_sig, ring, now_ts=now_ts) is False


def test_reloading_key_ring_and_source_builder() -> None:
    ring1 = SiteKeyRing(active="k1", keys={"k1": "secret-1"})
    ring2 = SiteKeyRing(active="k2", keys={"k1": "secret-1", "k2": "secret-2"})
    clock_now = [100.0]
    payloads = [ring2.dump(), "corrupt-json"]

    reloading = ReloadingKeyRing(
        ring1,
        load=lambda: payloads.pop(0),
        clock=lambda: clock_now[0],
        ttl_seconds=300.0,
    )
    assert reloading().active == "k1"
    clock_now[0] = 200.0
    assert reloading().active == "k1"
    clock_now[0] = 400.0
    assert reloading().active == "k2"
    clock_now[0] = 700.0
    # Corrupt reload keeps last known-good ring
    assert reloading().active == "k2"

    ephemeral_src = build_site_key_ring_source()
    assert ephemeral_src().active in ephemeral_src().keys

    static_src = build_site_key_ring_source(raw_keys=ring1.dump())
    assert static_src() == ring1

    class _FakeSsm:
        def get_parameter(self, *, Name: str, WithDecryption: bool) -> dict[str, object]:
            assert Name == "/svc/prod/SITE_SESSION_KEYS"
            assert WithDecryption is True
            return {"Parameter": {"Value": ring2.dump()}}

    ssm_src = build_site_key_ring_source(
        raw_keys=ring1.dump(),
        ssm_parameter_prefix="/svc/prod/",
        ssm_client=_FakeSsm(),
        reload_ttl_seconds=0.0,
    )
    assert ssm_src().active == "k2"


@given(ttl=st.integers(min_value=1, max_value=86_400))
def test_property_site_token_round_trip_and_tamper_rejection(ttl: int) -> None:
    ring = SiteKeyRing.generate(datetime(2026, 12, 25, 0, 0, tzinfo=UTC))
    now_ts = 1_798_156_800
    token = mint_site_token(ring, now_ts=now_ts, ttl_seconds=ttl)
    assert verify_site_token(token, ring, now_ts=now_ts + ttl - 1) is True
    assert verify_site_token(token, ring, now_ts=now_ts + ttl) is False

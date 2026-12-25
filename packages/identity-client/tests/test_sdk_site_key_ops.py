"""Frontdoor tests for identity_client.site_key_ops zero-downtime key rotation."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta

import pytest
from identity_client.site_gate import SiteKeyRing
from identity_client.site_key_ops import parse_duration, run_site_key_command


class _MemoryRingStore:
    def __init__(self, initial: SiteKeyRing | None = None) -> None:
        self.ring = initial
        self.events: list[str] = []

    def read(self) -> SiteKeyRing | None:
        return self.ring

    def write(self, ring: SiteKeyRing) -> None:
        self.events.append(f"ssm.write:{ring.active}:{sorted(ring.keys)}")
        self.ring = ring


class _MemoryEdgeKeys:
    def __init__(self, events: list[str]) -> None:
        self.store: dict[str, str] = {}
        self.events = events

    def kids(self) -> set[str]:
        return set(self.store)

    def put(self, kid: str, secret: str) -> None:
        self.events.append(f"kvs.put:{kid}")
        self.store[kid] = secret

    def delete(self, kid: str) -> None:
        self.events.append(f"kvs.delete:{kid}")
        self.store.pop(kid, None)


def test_parse_duration() -> None:
    assert parse_duration("13h") == timedelta(hours=13)
    assert parse_duration("30m") == timedelta(minutes=30)
    assert parse_duration("45s") == timedelta(seconds=45)
    assert parse_duration("2d") == timedelta(days=2)
    with pytest.raises(argparse.ArgumentTypeError):
        parse_duration("13w")


def test_site_key_ops_lifecycle_ordering_and_secret_redaction() -> None:
    events: list[str] = []
    ssm = _MemoryRingStore()
    edge = _MemoryEdgeKeys(events)
    logs: list[str] = []
    t0 = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)

    # Missing ring fails before init
    assert run_site_key_command("status", ssm, lambda: edge, now=t0, out=logs.append) == 1

    # Init creates SSM ring; second init refuses
    assert run_site_key_command("init", ssm, lambda: edge, now=t0, out=logs.append) == 0
    assert run_site_key_command("init", ssm, lambda: edge, now=t0, out=logs.append) == 1
    assert ssm.ring is not None
    kid1 = ssm.ring.active

    # Sync pushes kid1 to edge
    assert run_site_key_command("sync", ssm, lambda: edge, now=t0, out=logs.append) == 0
    assert edge.kids() == {kid1}

    # Rotate pushes kid2 to edge BEFORE writing active kid2 to SSM
    ssm.events = events
    t1 = t0 + timedelta(hours=1)
    assert run_site_key_command("rotate", ssm, lambda: edge, now=t1, out=logs.append) == 0
    kid2 = ssm.ring.active
    assert kid2 != kid1
    assert events[-2].startswith(f"kvs.put:{kid2}")
    assert events[-1].startswith(f"ssm.write:{kid2}")

    # Retire writes pruned SSM BEFORE deleting kid1 from edge
    events.clear()
    t2 = t0 + timedelta(hours=14)
    assert (
        run_site_key_command(
            "retire", ssm, lambda: edge, now=t2, older_than=timedelta(hours=13), out=logs.append
        )
        == 0
    )
    assert events[0] == f"ssm.write:{kid2}:['{kid2}']"
    assert events[1] == f"kvs.delete:{kid1}"
    assert edge.kids() == {kid2}

    # revoke-all rotates and immediately drops previous keys
    assert run_site_key_command("revoke-all", ssm, lambda: edge, now=t2, out=logs.append) == 0
    kid3 = ssm.ring.active
    assert kid3 != kid2
    assert edge.kids() == {kid3}

    # Status succeeds and no secret ever appears in output logs
    assert run_site_key_command("status", ssm, lambda: edge, now=t2, out=logs.append) == 0
    joined = "\n".join(logs)
    for secret in ssm.ring.keys.values():
        assert secret not in joined

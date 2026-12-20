"""Hypothesis property-based tests for audit hash-chain & webhook signing invariants."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any

from hypothesis import given
from hypothesis import strategies as st
from identity_client import verify_webhook_signature

from audit.domain import (
    GENESIS_HASH,
    AuditEventRecord,
    build_signed_webhook_headers,
    compute_event_hash,
    verify_hash_chain,
)

_SAFE_TEXT = st.text(min_size=1, max_size=32)
_OPT_ID = st.one_of(st.none(), _SAFE_TEXT)
_META_VALUE = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-1_000_000, max_value=1_000_000),
    st.text(max_size=24),
)
_METADATA = st.dictionaries(st.text(min_size=1, max_size=16), _META_VALUE, max_size=5)
_UTC_DT = st.datetimes(
    min_value=datetime(2020, 1, 1),
    max_value=datetime(2035, 1, 1),
    timezones=st.just(timezone.utc),
)


@st.composite
def audit_event_specs(draw: st.DrawFn) -> list[tuple[str, str | None, str | None, dict[str, Any], datetime]]:
    """Generate 1..10 event specifications for hash-chain construction."""
    count = draw(st.integers(min_value=1, max_value=10))
    specs = []
    for _ in range(count):
        specs.append(
            (
                draw(_SAFE_TEXT),
                draw(_OPT_ID),
                draw(_OPT_ID),
                draw(_METADATA),
                draw(_UTC_DT),
            )
        )
    return specs


def _build_chain(
    specs: list[tuple[str, str | None, str | None, dict[str, Any], datetime]],
) -> list[AuditEventRecord]:
    chain: list[AuditEventRecord] = []
    prev_hash = GENESIS_HASH
    for idx, (event_type, actor_id, subject_id, metadata, occurred_at) in enumerate(specs, start=1):
        event_hash = compute_event_hash(
            prev_hash=prev_hash,
            seq=idx,
            event_type=event_type,
            actor_id=actor_id,
            subject_id=subject_id,
            metadata=metadata,
            occurred_at=occurred_at,
        )
        chain.append(
            AuditEventRecord(
                seq=idx,
                event_type=event_type,
                actor_id=actor_id,
                subject_id=subject_id,
                metadata=metadata,
                occurred_at=occurred_at,
                prev_hash=prev_hash,
                event_hash=event_hash,
            )
        )
        prev_hash = event_hash
    return chain


def _flip_first_char(value: str) -> str:
    replacement = "b" if value[0] != "b" else "a"
    return replacement + value[1:]


@given(specs=audit_event_specs())
def test_intact_and_naive_roundtrip_chain_verifies(
    specs: list[tuple[str, str | None, str | None, dict[str, Any], datetime]],
) -> None:
    chain = _build_chain(specs)
    result = verify_hash_chain(chain)
    assert result.valid is True
    assert result.checked_count == len(chain)
    assert result.broken_seq is None

    naive_chain = [
        replace(record, occurred_at=record.occurred_at.replace(tzinfo=None))
        for record in chain
    ]
    naive_result = verify_hash_chain(naive_chain)
    assert naive_result.valid is True
    assert naive_result.checked_count == len(chain)


@given(
    specs=audit_event_specs(),
    target_idx=st.integers(min_value=0, max_value=9),
    field=st.sampled_from(
        ["event_type", "actor_id", "subject_id", "metadata", "occurred_at", "prev_hash", "event_hash", "seq"]
    ),
)
def test_single_field_mutation_fails_verification(
    specs: list[tuple[str, str | None, str | None, dict[str, Any], datetime]],
    target_idx: int,
    field: str,
) -> None:
    chain = _build_chain(specs)
    idx = target_idx % len(chain)
    target = chain[idx]

    if field == "event_type":
        mutated = replace(target, event_type=_flip_first_char(target.event_type))
    elif field == "actor_id":
        new_actor = "tampered-actor" if target.actor_id != "tampered-actor" else "other-actor"
        mutated = replace(target, actor_id=new_actor)
    elif field == "subject_id":
        new_subject = "tampered-subject" if target.subject_id != "tampered-subject" else "other-subject"
        mutated = replace(target, subject_id=new_subject)
    elif field == "metadata":
        mutated_meta = dict(target.metadata)
        mutated_meta["__tampered__"] = True
        mutated = replace(target, metadata=mutated_meta)
    elif field == "occurred_at":
        mutated = replace(target, occurred_at=target.occurred_at + timedelta(microseconds=1))
    elif field == "prev_hash":
        mutated = replace(target, prev_hash=_flip_first_char(target.prev_hash))
    elif field == "event_hash":
        mutated = replace(target, event_hash=_flip_first_char(target.event_hash))
    else:
        mutated = replace(target, seq=target.seq + 100)

    tampered_chain = list(chain)
    tampered_chain[idx] = mutated

    result = verify_hash_chain(tampered_chain)
    assert result.valid is False
    assert result.broken_seq is not None


@given(
    specs=audit_event_specs().filter(lambda items: len(items) >= 2),
    delete_idx=st.integers(min_value=0, max_value=8),
)
def test_non_terminal_deletion_and_reordering_fail_verification(
    specs: list[tuple[str, str | None, str | None, dict[str, Any], datetime]],
    delete_idx: int,
) -> None:
    chain = _build_chain(specs)
    idx = delete_idx % (len(chain) - 1)

    deleted_chain = chain[:idx] + chain[idx + 1 :]
    del_result = verify_hash_chain(deleted_chain)
    assert del_result.valid is False
    assert del_result.broken_seq is not None

    reordered_chain = list(chain)
    reordered_chain[idx], reordered_chain[idx + 1] = (
        reordered_chain[idx + 1],
        reordered_chain[idx],
    )
    reorder_result = verify_hash_chain(reordered_chain)
    assert reorder_result.valid is False
    assert reorder_result.broken_seq is not None


@given(
    secret=st.text(min_size=1, max_size=64),
    event_id=st.uuids().map(str),
    event_type=_SAFE_TEXT,
    data=_METADATA,
    timestamp=st.integers(min_value=1_700_000_000, max_value=2_000_000_000),
)
def test_signed_webhook_headers_verify_with_sdk(
    secret: str,
    event_id: str,
    event_type: str,
    data: dict[str, Any],
    timestamp: int,
) -> None:
    payload = {
        "event_id": event_id,
        "event_type": event_type,
        "occurred_at": "2026-12-18T00:00:00.000000Z",
        "data": data,
    }
    body_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    headers = build_signed_webhook_headers(secret, body_bytes, timestamp=timestamp)

    assert headers["Content-Type"] == "application/json"
    verified = verify_webhook_signature(
        secret,
        body_bytes,
        headers["X-Identity-Signature"],
        tolerance_seconds=300,
        now=timestamp,
    )
    assert verified.event_id == event_id
    assert verified.event_type == event_type
    assert verified.data == data


def test_audit_empty_chain_checked_counts_and_reasons() -> None:
    import pytest

    empty_res = verify_hash_chain([])
    assert empty_res.valid is True
    assert empty_res.checked_count == 0

    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    base_chain = _build_chain([("evt.one", "a", "s", {"b": 2, "a": 1}, now), ("evt.two", "a", "s", {}, now)])
    assert verify_hash_chain(base_chain).valid is True

    # Sequence mismatch reports exact checked_count and reason
    bad_seq = [base_chain[0], replace(base_chain[1], seq=9)]
    r_seq = verify_hash_chain(bad_seq)
    assert r_seq.valid is False and r_seq.checked_count == 2 and r_seq.reason is not None and "Sequence" in r_seq.reason

    # Prev hash mismatch reports exact checked_count and reason
    bad_prev = [base_chain[0], replace(base_chain[1], prev_hash="0" * 64)]
    r_prev = verify_hash_chain(bad_prev)
    assert r_prev.valid is False and r_prev.checked_count == 2 and r_prev.reason is not None and "Previous" in r_prev.reason

    # Digest mismatch reports exact checked_count and reason
    bad_digest = [base_chain[0], replace(base_chain[1], event_hash="f" * 64)]
    r_dig = verify_hash_chain(bad_digest)
    assert r_dig.valid is False and r_dig.checked_count == 2 and r_dig.reason is not None and "digest" in r_dig.reason

    # Key order independence proves sort_keys=True
    h1 = compute_event_hash(prev_hash=GENESIS_HASH, seq=1, event_type="e", actor_id=None, subject_id=None, metadata={"b": 1, "a": 2}, occurred_at=now)
    h2 = compute_event_hash(prev_hash=GENESIS_HASH, seq=1, event_type="e", actor_id=None, subject_id=None, metadata={"a": 2, "b": 1}, occurred_at=now)
    assert h1 == h2

    # Webhook empty secret / default timestamp
    with pytest.raises(ValueError, match="secret"):
        build_signed_webhook_headers("", b"{}")
    with pytest.raises(ValueError, match="secret"):
        build_signed_webhook_headers(None, b"{}")  # type: ignore[arg-type]
    live_headers = build_signed_webhook_headers("unit-key", b"{}")
    assert live_headers["X-Identity-Signature"].startswith("t=")

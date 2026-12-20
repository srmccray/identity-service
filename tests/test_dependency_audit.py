"""Unit and Hypothesis property tests for scripts/dependency_audit.py (TASK-0058)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from scripts.dependency_audit import (
    MIN_COOLDOWN_DAYS,
    build_audit_report,
    compute_cooldown_cutoff,
    format_refresh_commands,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


@given(
    st.datetimes(
        min_value=datetime(2020, 1, 1),
        max_value=datetime(2035, 12, 31),
        timezones=st.just(timezone.utc),
    ),
    st.integers(min_value=MIN_COOLDOWN_DAYS, max_value=90),
)
def test_property_cooldown_cutoff_respects_minimum_window(
    reference: datetime,
    cooldown_days: int,
) -> None:
    cutoff = compute_cooldown_cutoff(reference, cooldown_days=cooldown_days)
    assert (reference - cutoff).days == cooldown_days
    assert (reference - cutoff).total_seconds() >= MIN_COOLDOWN_DAYS * 86400


def test_short_cooldown_rejected_without_emergency_flag() -> None:
    now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="cooldown_days must be >="):
        compute_cooldown_cutoff(now, cooldown_days=3)
    cutoff = compute_cooldown_cutoff(now, cooldown_days=0, allow_emergency_cve=True)
    assert cutoff == now


def test_refresh_commands_and_report_structure() -> None:
    ref = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    report = build_audit_report(repo_root=REPO_ROOT, reference=ref, cooldown_days=7)
    assert report["passed"] is True
    assert report["cooldown_cutoff"] == "2026-12-12T00:00:00Z"
    cmds = format_refresh_commands(compute_cooldown_cutoff(ref, cooldown_days=7))
    assert "--exclude-newer 2026-12-12T00:00:00Z" in cmds["python_lock_refresh"]
    assert "npm ci --ignore-scripts" in cmds["node_audit"]
    assert "--supply-chain" in cmds["supply_chain_check"]

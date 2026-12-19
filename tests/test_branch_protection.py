"""Unit and Hypothesis property tests for scripts/verify_branch_protection.py (TASK-0022)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import verify_branch_protection as bp  # noqa: E402


def test_build_protection_payload_contains_all_required_checks() -> None:
    payload = bp.build_protection_payload()
    assert payload["enforce_admins"] is True
    assert payload["allow_force_pushes"] is False
    assert payload["allow_deletions"] is False
    assert payload["required_status_checks"]["strict"] is True
    assert payload["required_status_checks"]["contexts"] == list(bp.DEFAULT_REQUIRED_CHECKS)


def test_evaluate_branch_protection_accepts_full_policy_and_flags_missing() -> None:
    full_payload = {
        "required_status_checks": {
            "strict": True,
            "contexts": list(bp.DEFAULT_REQUIRED_CHECKS),
        },
        "enforce_admins": {"enabled": True},
    }
    ok_report = bp.evaluate_branch_protection(full_payload)
    assert ok_report.compliant is True
    assert ok_report.missing_checks == []
    assert ok_report.enforce_admins is True

    partial_payload = {
        "required_status_checks": {
            "strict": True,
            "checks": [{"context": bp.DEFAULT_REQUIRED_CHECKS[0]}],
        },
        "enforce_admins": {"enabled": False},
    }
    bad_report = bp.evaluate_branch_protection(partial_payload)
    assert bad_report.compliant is False
    assert len(bad_report.missing_checks) == 2
    assert bad_report.enforce_admins is False


def test_cli_check_handles_compliant_and_unprotected_responses() -> None:
    good_json = json.dumps(
        {
            "required_status_checks": {"contexts": list(bp.DEFAULT_REQUIRED_CHECKS)},
            "enforce_admins": {"enabled": True},
        }
    )

    def ok_runner(args: list[str], *, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(["gh", "api", *args], 0, stdout=good_json, stderr="")

    def not_found_runner(
        args: list[str], *, input_text: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            ["gh", "api", *args], 1, stdout="", stderr="gh: Branch not protected (HTTP 404)"
        )

    assert bp.main(["--check"], gh_runner=ok_runner) == 0
    assert bp.main(["--check", "--json"], gh_runner=not_found_runner) == 1


def test_evaluate_branch_protection_strips_required_check_whitespace() -> None:
    payload = {
        "required_status_checks": {"contexts": ["SpecOps Check"]},
        "enforce_admins": {"enabled": True},
    }
    report = bp.evaluate_branch_protection(payload, ["SpecOps Check "])
    assert report.compliant is True
    assert report.missing_checks == []


@settings(max_examples=50, deadline=None)
@given(
    required=st.lists(
        st.from_regex(r"[A-Za-z][A-Za-z0-9_-]{1,18}", fullmatch=True),
        min_size=1,
        max_size=5,
        unique=True,
    ),
    present_mask=st.lists(st.booleans(), min_size=1, max_size=5),
)
def test_missing_any_required_check_always_fails_compliance(
    required: list[str],
    present_mask: list[bool],
) -> None:
    configured = [
        check
        for idx, check in enumerate(required)
        if present_mask[idx % len(present_mask)]
    ]
    payload = {
        "required_status_checks": {"contexts": configured},
        "enforce_admins": {"enabled": True},
    }
    report = bp.evaluate_branch_protection(payload, required)
    expected_missing = [c for c in required if c not in configured]
    assert report.missing_checks == expected_missing
    assert report.compliant is (len(expected_missing) == 0)

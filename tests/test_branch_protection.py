"""Unit and Hypothesis property tests for platform_ci.specops_guard.branch_protection."""

from __future__ import annotations

import json

from hypothesis import given, settings
from hypothesis import strategies as st
from platform_ci.specops_guard import (
    build_protection_payload,
    evaluate_branch_protection,
    inspect_or_apply_branch_protection,
)

_REQUIRED_CHECKS = (
    "SpecOps Invariant & Health Check",
    "Test & SpecOps Gate",
    "PostgreSQL Alembic Migration Gate",
)


def test_build_protection_payload_contains_all_required_checks() -> None:
    payload = build_protection_payload(_REQUIRED_CHECKS)
    assert payload["enforce_admins"] is True
    checks_cfg = payload["required_status_checks"]
    assert isinstance(checks_cfg, dict)
    assert checks_cfg["strict"] is True
    assert checks_cfg["contexts"] == list(_REQUIRED_CHECKS)


def test_evaluate_branch_protection_accepts_full_policy_and_flags_missing() -> None:
    full_payload = {
        "required_status_checks": {
            "strict": True,
            "contexts": list(_REQUIRED_CHECKS),
        },
        "enforce_admins": {"enabled": True},
    }
    ok_report = evaluate_branch_protection(
        full_payload,
        repo="srmccray/identity-service",
        branch="main",
        required_checks=_REQUIRED_CHECKS,
    )
    assert ok_report.compliant is True
    assert ok_report.missing_checks == ()
    assert ok_report.enforce_admins is True

    partial_payload = {
        "required_status_checks": {
            "strict": True,
            "checks": [{"context": _REQUIRED_CHECKS[0]}],
        },
        "enforce_admins": {"enabled": False},
    }
    bad_report = evaluate_branch_protection(
        partial_payload,
        repo="srmccray/identity-service",
        branch="main",
        required_checks=_REQUIRED_CHECKS,
    )
    assert bad_report.compliant is False
    assert len(bad_report.missing_checks) == 2
    assert bad_report.enforce_admins is False


def test_cli_check_handles_compliant_and_unprotected_responses() -> None:
    good_json = json.dumps(
        {
            "required_status_checks": {"contexts": list(_REQUIRED_CHECKS)},
            "enforce_admins": {"enabled": True},
        }
    )

    def ok_runner(args: list[str], *, input_text: str | None = None) -> tuple[int, str, str]:
        return 0, good_json, ""

    def not_found_runner(args: list[str], *, input_text: str | None = None) -> tuple[int, str, str]:
        return 1, "", "gh: Branch not protected (HTTP 404)"

    ok_res = inspect_or_apply_branch_protection(
        repo="srmccray/identity-service",
        branch="main",
        required_checks=_REQUIRED_CHECKS,
        runner=ok_runner,
    )
    bad_res = inspect_or_apply_branch_protection(
        repo="srmccray/identity-service",
        branch="main",
        required_checks=_REQUIRED_CHECKS,
        runner=not_found_runner,
    )
    assert ok_res.compliant is True
    assert bad_res.compliant is False


def test_evaluate_branch_protection_strips_required_check_whitespace() -> None:
    payload = {
        "required_status_checks": {"contexts": ["SpecOps Check"]},
        "enforce_admins": {"enabled": True},
    }
    report = evaluate_branch_protection(
        payload,
        repo="srmccray/identity-service",
        branch="main",
        required_checks=["SpecOps Check "],
    )
    assert report.compliant is True
    assert report.missing_checks == ()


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
    report = evaluate_branch_protection(
        payload,
        repo="srmccray/identity-service",
        branch="main",
        required_checks=required,
    )
    expected_missing = tuple(c for c in required if c not in configured)
    assert report.missing_checks == expected_missing
    assert report.compliant is (len(expected_missing) == 0)

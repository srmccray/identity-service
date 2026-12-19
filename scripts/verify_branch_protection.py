"""Verify or configure GitHub branch protection required status checks on main (TASK-0022)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any

DEFAULT_REPO = "srmccray/identity-service"
DEFAULT_BRANCH = "main"
DEFAULT_REQUIRED_CHECKS: tuple[str, ...] = (
    "SpecOps Invariant & Health Check",
    "Test & SpecOps Gate",
    "PostgreSQL Alembic Migration Gate",
)


@dataclass(frozen=True)
class BranchProtectionReport:
    """Result of evaluating GitHub branch protection settings."""

    compliant: bool
    protected: bool
    enforce_admins: bool
    configured_checks: list[str]
    missing_checks: list[str]
    issues: list[str]


def build_protection_payload(
    required_checks: Sequence[str] = DEFAULT_REQUIRED_CHECKS,
) -> dict[str, Any]:
    """Build GitHub REST API payload for enforcing required status checks."""
    deduped = list(dict.fromkeys(required_checks))
    return {
        "required_status_checks": {
            "strict": True,
            "contexts": deduped,
        },
        "enforce_admins": True,
        "required_pull_request_reviews": {
            "required_approving_review_count": 0,
            "dismiss_stale_reviews": True,
        },
        "restrictions": None,
        "allow_force_pushes": False,
        "allow_deletions": False,
    }


def _extract_contexts(payload: dict[str, Any]) -> list[str]:
    rsc = payload.get("required_status_checks")
    if not isinstance(rsc, dict):
        return []
    contexts: list[str] = []
    for item in rsc.get("contexts") or []:
        if isinstance(item, str) and item.strip():
            contexts.append(item.strip())
    for check in rsc.get("checks") or []:
        if isinstance(check, dict):
            ctx = check.get("context")
            if isinstance(ctx, str) and ctx.strip():
                contexts.append(ctx.strip())
    return sorted(set(contexts))


def evaluate_branch_protection(
    payload: dict[str, Any] | None,
    required_checks: Sequence[str] = DEFAULT_REQUIRED_CHECKS,
) -> BranchProtectionReport:
    """Evaluate a GitHub branch protection API payload against required checks."""
    normalized_required = [check.strip() for check in required_checks if check.strip()]
    if not payload or not isinstance(payload, dict):
        return BranchProtectionReport(
            compliant=False,
            protected=False,
            enforce_admins=False,
            configured_checks=[],
            missing_checks=normalized_required,
            issues=["Branch is not protected or protection metadata is unavailable."],
        )

    configured = _extract_contexts(payload)
    configured_set = set(configured)
    missing = [check for check in normalized_required if check not in configured_set]

    enforce_raw = payload.get("enforce_admins")
    enforce_admins = (
        bool(enforce_raw.get("enabled"))
        if isinstance(enforce_raw, dict)
        else bool(enforce_raw)
    )

    issues: list[str] = []
    if missing:
        issues.append(f"Missing required status checks: {', '.join(missing)}")
    if not enforce_admins:
        issues.append("enforce_admins is disabled.")

    return BranchProtectionReport(
        compliant=(not missing),
        protected=True,
        enforce_admins=enforce_admins,
        configured_checks=configured,
        missing_checks=missing,
        issues=issues,
    )


def _run_gh_api(args: list[str], *, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["gh", "api", *args],
        input=input_text,
        capture_output=True,
        text=True,
        check=False,
    )


def main(
    argv: list[str] | None = None,
    *,
    gh_runner: Callable[..., subprocess.CompletedProcess[str]] = _run_gh_api,
) -> int:
    """CLI entry point to inspect or apply main branch protection rules."""
    parser = argparse.ArgumentParser(description="Verify or apply GitHub branch protection.")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--branch", default=DEFAULT_BRANCH)
    parser.add_argument("--check", action="store_true", help="Inspect current protection (default).")
    parser.add_argument("--apply", action="store_true", help="Apply required protection policy.")
    parser.add_argument("--json", dest="as_json", action="store_true")
    parser.add_argument(
        "--required-check",
        dest="required_checks",
        action="append",
        default=None,
    )
    args = parser.parse_args(argv)
    required = tuple(args.required_checks) if args.required_checks else DEFAULT_REQUIRED_CHECKS
    endpoint = f"repos/{args.repo}/branches/{args.branch}/protection"

    if args.apply:
        payload = build_protection_payload(required)
        res = gh_runner(
            ["--method", "PUT", endpoint, "--input", "-"],
            input_text=json.dumps(payload),
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout).strip()
            sys.stderr.write(f"ERROR: Could not apply branch protection on {endpoint}: {err}\n")
            return 1

    res = gh_runner([endpoint])
    if res.returncode != 0:
        report = evaluate_branch_protection(None, required)
        detail = (res.stderr or res.stdout).strip()
        if detail and "404" not in detail:
            report = BranchProtectionReport(
                **{**asdict(report), "issues": [f"GitHub API query failed: {detail}"]}
            )
    else:
        try:
            data = json.loads(res.stdout)
        except json.JSONDecodeError:
            data = None
        report = evaluate_branch_protection(data, required)

    if args.as_json:
        sys.stdout.write(json.dumps(asdict(report), indent=2) + "\n")
    elif report.compliant:
        sys.stdout.write(
            f"OK: {args.repo}@{args.branch} enforces required checks: "
            f"{', '.join(required)}\n"
        )
    else:
        for issue in report.issues:
            sys.stderr.write(f"FAIL: {issue}\n")

    return 0 if report.compliant else 1


if __name__ == "__main__":
    raise SystemExit(main())

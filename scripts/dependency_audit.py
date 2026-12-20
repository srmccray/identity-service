"""Periodic read-only dependency audit and release-age cooldown helper (ADR-0020, TASK-0058)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

MIN_COOLDOWN_DAYS = 7


def compute_cooldown_cutoff(
    reference: datetime | None = None,
    *,
    cooldown_days: int = MIN_COOLDOWN_DAYS,
    allow_emergency_cve: bool = False,
) -> datetime:
    """Return UTC release-age cutoff timestamp enforcing >= 7 day cooldown unless emergency override."""
    if not allow_emergency_cve and cooldown_days < MIN_COOLDOWN_DAYS:
        raise ValueError(
            f"cooldown_days must be >= {MIN_COOLDOWN_DAYS} unless allow_emergency_cve=True (got {cooldown_days})"
        )
    if cooldown_days < 0:
        raise ValueError(f"cooldown_days must be non-negative (got {cooldown_days})")
    now_utc = (reference if reference is not None else datetime.now(timezone.utc)).astimezone(timezone.utc)
    return now_utc - timedelta(days=cooldown_days)


def format_refresh_commands(cutoff: datetime) -> dict[str, str]:
    """Generate copy-pasteable manual dependency review and refresh commands."""
    cutoff_iso = cutoff.strftime("%Y-%m-%dT00:00:00Z")
    return {
        "python_lock_refresh": f"uv lock --upgrade --exclude-newer {cutoff_iso}",
        "python_audit": (
            "uv export --frozen --no-editable --no-emit-workspace --no-hashes -o /tmp/audit-reqs.txt "
            "&& uv run pip-audit -r /tmp/audit-reqs.txt --no-deps --disable-pip "
            "&& rm -f /tmp/audit-reqs.txt"
        ),
        "node_audit": "cd infra && npm ci --ignore-scripts && npm audit --audit-level=high",
        "supply_chain_check": "uv run python scripts/ci_invariants.py --supply-chain",
    }


def _run_cmd(cmd: list[str], *, cwd: Path) -> tuple[bool, str]:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    output = (proc.stdout + "\n" + proc.stderr).strip()
    return proc.returncode == 0, output


def build_audit_report(
    *,
    repo_root: Path,
    cooldown_days: int = MIN_COOLDOWN_DAYS,
    allow_emergency_cve: bool = False,
    run_audits: bool = False,
    reference: datetime | None = None,
) -> dict[str, Any]:
    """Build structured dependency-review report with cooldown cutoff and optional live audit results."""
    cutoff = compute_cooldown_cutoff(
        reference,
        cooldown_days=cooldown_days,
        allow_emergency_cve=allow_emergency_cve,
    )
    report: dict[str, Any] = {
        "generated_at": (reference or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(),
        "cooldown_days": cooldown_days,
        "cooldown_cutoff": cutoff.strftime("%Y-%m-%dT00:00:00Z"),
        "emergency_cve_override": allow_emergency_cve,
        "manual_refresh_commands": format_refresh_commands(cutoff),
        "audits": {},
        "passed": True,
    }
    if run_audits:
        invariants_ok, invariants_out = _run_cmd(
            [sys.executable, "scripts/ci_invariants.py", "--supply-chain"],
            cwd=repo_root,
        )
        node_ok, node_out = _run_cmd(
            ["npm", "audit", "--audit-level=high"],
            cwd=repo_root / "infra",
        )
        report["audits"] = {
            "supply_chain_invariants": {"ok": invariants_ok, "detail": invariants_out},
            "npm_audit": {"ok": node_ok, "detail": node_out},
        }
        report["passed"] = invariants_ok and node_ok
    return report


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for periodic read-only dependency audit reporting."""
    parser = argparse.ArgumentParser(description="Report dependency cooldown cutoff and audit status.")
    parser.add_argument("--cooldown-days", type=int, default=MIN_COOLDOWN_DAYS)
    parser.add_argument("--allow-emergency-cve", action="store_true")
    parser.add_argument("--run-audits", action="store_true")
    parser.add_argument("--json", dest="as_json", action="store_true")
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parent.parent
    report = build_audit_report(
        repo_root=repo_root,
        cooldown_days=args.cooldown_days,
        allow_emergency_cve=args.allow_emergency_cve,
        run_audits=args.run_audits,
    )
    if args.as_json:
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    else:
        sys.stdout.write(
            f"Dependency Audit Report (cooldown={report['cooldown_days']}d, "
            f"cutoff={report['cooldown_cutoff']})\n"
        )
        for label, cmd in report["manual_refresh_commands"].items():
            sys.stdout.write(f"  - {label}: {cmd}\n")
        for name, res in report["audits"].items():
            status = "OK" if res["ok"] else "FAIL"
            sys.stdout.write(f"  [{status}] {name}\n")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""BDD acceptance tests for Milestone 3c (US-0021, US-0022, US-0023)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from platform_ci.core import PlatformCiConfig
from platform_ci.supply_chain import (
    MIN_COOLDOWN_DAYS,
    compute_cooldown_cutoff,
    find_external_cdn_assets,
    find_unpinned_docker_images,
    find_unpinned_github_actions,
    find_unpinned_node_deps,
    find_unpinned_uvx_calls,
    run_supply_chain_checks,
)
from pytest_bdd import given, scenarios, then, when

ROOT = Path(__file__).resolve().parent.parent

scenarios("milestone3c.feature")


@given("the Python and Node manifests, lockfiles, and CI workflows", target_fixture="m3c_p0")
def given_m3c_p0() -> dict[str, str]:
    return {
        "pyproject": (ROOT / "pyproject.toml").read_text(encoding="utf-8"),
        "ci": (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"),
        "deploy": (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8"),
    }


@when("dependency locking and audit configurations are inspected")
def when_inspect_p0(m3c_p0: dict[str, str]) -> None:
    assert m3c_p0["ci"]


@then("infra uses exact versions, package-lock.json, ignore-scripts, npm ci, and npm audit")
def then_infra_locked(m3c_p0: dict[str, str]) -> None:
    sc_cfg = PlatformCiConfig.from_pyproject(ROOT).supply_chain
    assert find_unpinned_node_deps(ROOT, sc_cfg) == []
    assert "npm ci --ignore-scripts" in m3c_p0["ci"] or "verify-cdk@" in m3c_p0["ci"]
    assert "reusable-deploy-serverless.yml@" in m3c_p0["deploy"]
    assert "npm audit --audit-level=high" in m3c_p0["ci"] or "verify-cdk@" in m3c_p0["ci"]


@then("Python dev tools are locked in uv.lock with zero unpinned uvx calls and full pip-audit")
def then_python_locked(m3c_p0: dict[str, str]) -> None:
    assert find_unpinned_uvx_calls(ROOT) == []
    for tool in ("mypy==", "pip-audit==", "ruff=="):
        assert tool in m3c_p0["pyproject"]
    assert "uv export --frozen --no-editable" in m3c_p0["ci"]
    assert "--no-dev" not in m3c_p0["ci"].split("pip-audit")[0].splitlines()[-1]


@given("all workflow files, Dockerfile, portal assets, and supply-chain invariants", target_fixture="m3c_p1")
def given_m3c_p1() -> Path:
    return ROOT


@when("pinning invariants execute across the repository")
def when_run_pinning(m3c_p1: Path) -> None:
    assert m3c_p1.is_dir()


@then("every GitHub Action is SHA-pinned and every Docker image is digest-pinned")
def then_shas_and_digests(m3c_p1: Path) -> None:
    assert find_unpinned_github_actions(m3c_p1) == []
    assert find_unpinned_docker_images(m3c_p1) == []


@then("zero external CDN assets exist in portal and supply-chain checks pass cleanly")
def then_zero_cdn_and_all_pass(m3c_p1: Path) -> None:
    sc_cfg = PlatformCiConfig.from_pyproject(m3c_p1).supply_chain
    assert find_external_cdn_assets(m3c_p1, sc_cfg) == []
    assert run_supply_chain_checks(m3c_p1, sc_cfg).findings == ()


@given("dependabot.yml, dependency-audit.yml, dependency_audit.py, AGENTS.md, and docs", target_fixture="m3c_p2")
def given_m3c_p2() -> dict[str, str]:
    return {
        "dependabot": (ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"),
        "audit_wf": (ROOT / ".github/workflows/dependency-audit.yml").read_text(encoding="utf-8"),
        "agents": (ROOT / "AGENTS.md").read_text(encoding="utf-8"),
        "runbook": (ROOT / "docs/how-to/infra/dependency-review.md").read_text(encoding="utf-8"),
        "how_to": (ROOT / "docs/how-to/infra/index.md").read_text(encoding="utf-8"),
        "reference": (ROOT / "docs/reference/infra/index.md").read_text(encoding="utf-8"),
    }


@when("periodic review automation and governance documentation are inspected")
def when_inspect_p2(m3c_p2: dict[str, str]) -> None:
    assert m3c_p2["dependabot"]


@then("automated Dependabot version-bump PRs are disabled across all ecosystems")
def then_dependabot_disabled(m3c_p2: dict[str, str]) -> None:
    assert m3c_p2["dependabot"].count("open-pull-requests-limit: 0") == 4


@then("the read-only monthly audit enforces a 7-day release-age cooldown window")
def then_monthly_audit_cooldown(m3c_p2: dict[str, str]) -> None:
    wf = m3c_p2["audit_wf"]
    assert "0 8 1 * *" in wf
    assert "workflow_dispatch" in wf
    assert "contents: read" in wf
    assert "reusable-dependency-audit.yml@" in wf
    assert 'cooldown-days: "7"' in wf
    now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    cutoff = compute_cooldown_cutoff(now, cooldown_days=MIN_COOLDOWN_DAYS)
    assert (now - cutoff).days >= 7


@then("AGENTS.md and Diataxis docs document the human-reviewed dependency update process")
def then_governance_docs(m3c_p2: dict[str, str]) -> None:
    assert "ADR-0020" in m3c_p2["agents"]
    assert "7 day" in m3c_p2["agents"]
    assert "ADR-0020" in m3c_p2["runbook"] and "PRD-0007" in m3c_p2["runbook"]
    assert "dependency-review.md" in m3c_p2["how_to"]
    assert "dependency-audit.yml" in m3c_p2["reference"]

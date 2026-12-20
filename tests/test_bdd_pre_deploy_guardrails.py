"""Executable pytest-bdd scenarios for US-0012, US-0013, and US-0014 (TASK-0026)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from pytest_bdd import given, scenarios, then, when

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import ci_invariants, lambda_smoke, smoke_check, verify_branch_protection  # noqa: E402

scenarios("pre_deploy_guardrails.feature")


@pytest.fixture
def guard_ctx() -> dict[str, Any]:
    return {}


@given("the Lambda packaging and smoke scripts in the repository")
def given_packaging_scripts(guard_ctx: dict[str, Any]) -> None:
    guard_ctx["pkg"] = REPO_ROOT / "scripts" / "package_lambda.sh"
    assert guard_ctx["pkg"].is_file()
    assert (REPO_ROOT / "scripts" / "lambda_smoke.py").is_file()


@when('"scripts/package_lambda.sh --check" and "scripts/lambda_smoke.py" execute')
def when_run_packaging_and_smoke(guard_ctx: dict[str, Any]) -> None:
    guard_ctx["pkg_res"] = subprocess.run(
        ["bash", str(guard_ctx["pkg"]), "--check"],
        check=True,
        capture_output=True,
        text=True,
    )
    guard_ctx["smoke_statuses"] = lambda_smoke.verify_lambda_handler()


@then("packaging checks pass and lambda_handler serves /healthz and OIDC discovery with status 200")
def then_packaging_and_smoke_ok(guard_ctx: dict[str, Any]) -> None:
    assert "OK:" in guard_ctx["pkg_res"].stdout
    assert guard_ctx["smoke_statuses"] == {
        "/healthz": 200,
        "/.well-known/openid-configuration": 200,
    }


@given('the CDK project under "infra/" and GitHub Actions workflows')
def given_infra_and_workflows(guard_ctx: dict[str, Any]) -> None:
    guard_ctx["deploy_yml"] = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(
        encoding="utf-8"
    )
    guard_ctx["ci_yml"] = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )


@when('"npm test" runs inside "infra/" and workflow YAML is checked')
def when_run_infra_tests(guard_ctx: dict[str, Any]) -> None:
    if (REPO_ROOT / "infra" / "node_modules").is_dir():
        cmd = ["npm", "test"]
        cwd = REPO_ROOT / "infra"
    else:
        cmd = ["node", "--test", str(REPO_ROOT / "infra" / "tests" / "stack.test.mjs")]
        cwd = REPO_ROOT
    guard_ctx["infra_res"] = subprocess.run(
        cmd,
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )


@then(
    "synthesized CloudFormation assertions pass and deploy.yml enforces "
    "non-cancelling concurrency and Postgres 16 migrations"
)
def then_infra_and_workflows_ok(guard_ctx: dict[str, Any]) -> None:
    assert "fail 0" in guard_ctx["infra_res"].stdout
    assert "cancel-in-progress: false" in guard_ctx["deploy_yml"]
    assert "postgres:16" in guard_ctx["deploy_yml"]
    assert "infra_portal:" in guard_ctx["ci_yml"]
    assert "uv run ruff check" in guard_ctx["ci_yml"]


@given('"scripts/install_hooks.sh" and "scripts/smoke_check.py"')
def given_hooks_and_smoke(guard_ctx: dict[str, Any]) -> None:
    guard_ctx["install_sh"] = REPO_ROOT / "scripts" / "install_hooks.sh"
    assert guard_ctx["install_sh"].is_file()


@when("hooks are verified and smoke checks run against healthy and unhealthy responses")
def when_verify_hooks_and_smoke(guard_ctx: dict[str, Any], tmp_path: Path) -> None:
    hook_repo = tmp_path / "hook_repo"
    subprocess.run(["git", "init", "-b", "main", str(hook_repo)], check=True, capture_output=True)
    subprocess.run(
        ["bash", str(guard_ctx["install_sh"]), "--repo", str(hook_repo)],
        check=True,
        capture_output=True,
        text=True,
    )
    guard_ctx["hook_res"] = subprocess.run(
        ["bash", str(guard_ctx["install_sh"]), "--repo", str(hook_repo), "--check"],
        check=True,
        capture_output=True,
        text=True,
    )
    base = "https://auth.stephenmccray.com"

    def bad_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/healthz":
            return httpx.Response(503, text="down")
        return httpx.Response(200, text="<!doctype html><html></html>")

    with httpx.Client(transport=httpx.MockTransport(bad_handler)) as client:
        guard_ctx["bad_smoke"] = smoke_check.run_smoke_checks(
            base, retries=1, retry_delay=0, client=client
        )


@then("managed hooks are installed and synchronized and smoke checks reject broken endpoints")
def then_hooks_and_smoke_ok(guard_ctx: dict[str, Any]) -> None:
    assert "OK:" in guard_ctx["hook_res"].stdout
    assert any(not res.ok for res in guard_ctx["bad_smoke"])


@given('"scripts/ci_invariants.py" and "scripts/verify_branch_protection.py"')
def given_invariants_and_bp(guard_ctx: dict[str, Any]) -> None:
    assert (REPO_ROOT / "scripts" / "ci_invariants.py").is_file()
    assert (REPO_ROOT / "scripts" / "verify_branch_protection.py").is_file()


@when("invariant checks execute against the repository and protection reports are evaluated")
def when_run_invariants_and_bp(guard_ctx: dict[str, Any]) -> None:
    guard_ctx["inv_rc"] = ci_invariants.main(
        ["--file-limits", "--numbering", "--registries", "--links"],
        repo_root=REPO_ROOT,
    )
    guard_ctx["bp_bad"] = verify_branch_protection.evaluate_branch_protection(None)


@then(
    "zero oversized files, duplicate IDs, missing registry entries, "
    "or broken relative links are reported"
)
def then_invariants_ok(guard_ctx: dict[str, Any]) -> None:
    assert guard_ctx["inv_rc"] == 0
    assert guard_ctx["bp_bad"].compliant is False

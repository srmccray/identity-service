"""Executable pytest-bdd scenarios for US-0012, US-0013, and US-0014 (TASK-0026)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from platform_ci.cli.main import main as platform_main
from platform_ci.scaffold import install_git_hooks, run_smoke_checks, verify_lambda_handler
from platform_ci.specops_guard import evaluate_branch_protection
from pytest_bdd import given, scenarios, then, when

REPO_ROOT = Path(__file__).resolve().parent.parent

scenarios("pre_deploy_guardrails.feature")


@pytest.fixture
def guard_ctx() -> dict[str, Any]:
    return {}


@given("the Lambda packaging and smoke scripts in the repository")
def given_packaging_scripts(guard_ctx: dict[str, Any]) -> None:
    guard_ctx["pkg"] = REPO_ROOT / "scripts" / "package_lambda.sh"
    assert guard_ctx["pkg"].is_file()


@when('"scripts/package_lambda.sh --check" and "scripts/lambda_smoke.py" execute')
def when_run_packaging_and_smoke(guard_ctx: dict[str, Any]) -> None:
    guard_ctx["pkg_res"] = subprocess.run(
        ["bash", str(guard_ctx["pkg"]), "--check"],
        check=True,
        capture_output=True,
        text=True,
    )
    ok, msgs = verify_lambda_handler("lambda_handler:handler", default_test_env=True, check_oidc=True)
    guard_ctx["smoke_ok"] = ok
    guard_ctx["smoke_msgs"] = msgs


@then("packaging checks pass and lambda_handler serves /healthz and OIDC discovery with status 200")
def then_packaging_and_smoke_ok(guard_ctx: dict[str, Any]) -> None:
    assert "OK:" in guard_ctx["pkg_res"].stdout
    assert guard_ctx["smoke_ok"] is True
    assert any("/healthz" in m for m in guard_ctx["smoke_msgs"])
    assert any("/.well-known/openid-configuration" in m for m in guard_ctx["smoke_msgs"])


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
    assert "reusable-deploy-serverless.yml@" in guard_ctx["deploy_yml"]
    assert "postgres:16" in guard_ctx["ci_yml"]
    assert "infra_portal:" in guard_ctx["ci_yml"]
    assert "uv run ruff check" in guard_ctx["ci_yml"]


@given('"scripts/install_hooks.sh" and "scripts/smoke_check.py"')
def given_hooks_and_smoke(guard_ctx: dict[str, Any]) -> None:
    guard_ctx["base_url"] = "https://auth.stephenmccray.com"


@when("hooks are verified and smoke checks run against healthy and unhealthy responses")
def when_verify_hooks_and_smoke(guard_ctx: dict[str, Any], tmp_path: Path) -> None:
    hook_repo = tmp_path / "hook_repo"
    subprocess.run(["git", "init", "-b", "main", str(hook_repo)], check=True, capture_output=True)
    install_git_hooks(hook_repo)
    guard_ctx["hook_res"] = install_git_hooks(hook_repo, check_only=True)
    base = "https://auth.stephenmccray.com"

    def bad_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/healthz":
            return httpx.Response(503, text="down")
        return httpx.Response(200, text="<!doctype html><html></html>")

    with httpx.Client(transport=httpx.MockTransport(bad_handler)) as client:
        _, guard_ctx["bad_smoke"] = run_smoke_checks(
            base,
            check_db=True,
            retries=1,
            retry_delay=0.0,
            fetcher=lambda url, t: (
                (r := client.get(url, timeout=t)).status_code,
                dict(r.headers),
                r.text,
            ),
        )


@then("managed hooks are installed and synchronized and smoke checks reject broken endpoints")
def then_hooks_and_smoke_ok(guard_ctx: dict[str, Any]) -> None:
    assert guard_ctx["hook_res"].compliant is True
    assert any(not res.passed for res in guard_ctx["bad_smoke"])


@given('"scripts/ci_invariants.py" and "scripts/verify_branch_protection.py"')
def given_invariants_and_bp(guard_ctx: dict[str, Any]) -> None:
    guard_ctx["repo"] = REPO_ROOT


@when("invariant checks execute against the repository and protection reports are evaluated")
def when_run_invariants_and_bp(guard_ctx: dict[str, Any]) -> None:
    guard_ctx["inv_rc"] = platform_main(["invariants", "--all", "--repo-root", str(REPO_ROOT)])
    guard_ctx["bp_bad"] = evaluate_branch_protection(
        None,
        repo="srmccray/identity-service",
        branch="main",
        required_checks=["SpecOps Invariant & Health Check"],
    )


@then(
    "zero oversized files, duplicate IDs, missing registry entries, "
    "or broken relative links are reported"
)
def then_invariants_ok(guard_ctx: dict[str, Any]) -> None:
    assert guard_ctx["inv_rc"] == 0
    assert guard_ctx["bp_bad"].compliant is False

"""Executable pytest-bdd acceptance suite for Milestone 4 (US-0024, US-0025)."""

from __future__ import annotations

import ast
from pathlib import Path

from pytest_bdd import given, scenarios, then, when

ROOT = Path(__file__).resolve().parent.parent
DOMAIN_BCS = frozenset({"audit", "authn", "authz", "identity", "tenants"})

scenarios("milestone4.feature")


@given("the scheduled workflows and pyproject mutation configuration", target_fixture="m4_ops")
def given_m4_ops() -> dict[str, str]:
    return {
        "canary": (ROOT / ".github/workflows/canary.yml").read_text(encoding="utf-8"),
        "mutation": (ROOT / ".github/workflows/mutation.yml").read_text(encoding="utf-8"),
        "audit": (ROOT / ".github/workflows/dependency-audit.yml").read_text(encoding="utf-8"),
        "pyproject": (ROOT / "pyproject.toml").read_text(encoding="utf-8"),
    }


@when("operational workflow contracts are inspected")
def when_inspect_ops(m4_ops: dict[str, str]) -> None:
    assert m4_ops["pyproject"]


@then("canary, mutation, and dependency audit workflows support schedule and workflow_dispatch")
def then_scheduled_and_dispatch(m4_ops: dict[str, str]) -> None:
    for key in ("canary", "mutation", "audit"):
        assert "schedule:" in m4_ops[key]
        assert "workflow_dispatch" in m4_ops[key]


@then("mutation testing uses mutmut 3 configuration with --all true and --require-mutants")
def then_mutmut3_config(m4_ops: dict[str, str]) -> None:
    assert "[tool.mutmut]" in m4_ops["pyproject"]
    assert "disable_mutation_types" in m4_ops["pyproject"]
    assert "--all true" in m4_ops["mutation"]
    assert "--require-mutants" in m4_ops["mutation"]
    assert "--paths-to-mutate" not in m4_ops["mutation"]


@given("the CDK deploy role and stack definitions", target_fixture="m4_cdk")
def given_m4_cdk() -> dict[str, str]:
    return {
        "deploy_role": (ROOT / "infra/lib/deploy-role.ts").read_text(encoding="utf-8"),
        "stack": (ROOT / "infra/lib/identity-service-stack.ts").read_text(encoding="utf-8"),
        "bin": (ROOT / "infra/bin/infra.ts").read_text(encoding="utf-8"),
    }


@when("the preflight role contract is inspected")
def when_inspect_cdk(m4_cdk: dict[str, str]) -> None:
    assert m4_cdk["stack"]


@then("createGitHubPreflightRole is defined and PreflightRoleArn is exported")
def then_preflight_exported(m4_cdk: dict[str, str]) -> None:
    assert "createGitHubPreflightRole" in m4_cdk["deploy_role"]
    assert "identity-service-preflight" in m4_cdk["deploy_role"]
    assert "PreflightRoleArn" in m4_cdk["stack"]
    assert "cdk-*-lookup-role-*" in m4_cdk["deploy_role"]


@then("optional ALERT_EMAIL fallback is supported in the CDK entrypoint")
def then_alert_email_fallback(m4_cdk: dict[str, str]) -> None:
    assert "process.env.ALERT_EMAIL" in m4_cdk["bin"]


@given("the src/composition package and src/core shared kernel", target_fixture="m4_arch")
def given_m4_arch() -> dict[str, Path]:
    return {
        "composition": ROOT / "src/composition",
        "core": ROOT / "src/core",
        "lambda": ROOT / "lambda_handler.py",
        "export": ROOT / "scripts/export_openapi.py",
    }


@when("module imports and public entrypoints are inspected")
def when_inspect_arch(m4_arch: dict[str, Path]) -> None:
    assert m4_arch["composition"].is_dir()


@then("src/composition hosts app, milestone2_wiring, and openapi_export")
def then_composition_files(m4_arch: dict[str, Path]) -> None:
    for name in ("__init__.py", "app.py", "milestone2_wiring.py", "openapi_export.py"):
        assert (m4_arch["composition"] / name).is_file()
    for moved in ("app.py", "milestone2_wiring.py", "openapi_export.py"):
        assert not (m4_arch["core"] / moved).exists()


@then("src/core imports zero modules from domain bounded contexts")
def then_core_acyclic(m4_arch: dict[str, Path]) -> None:
    for py_file in sorted(m4_arch["core"].glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".", 1)[0] not in DOMAIN_BCS
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".", 1)[0] not in DOMAIN_BCS


@then("lambda_handler and export_openapi import from composition")
def then_entrypoints_updated(m4_arch: dict[str, Path]) -> None:
    assert "from composition.app import app" in m4_arch["lambda"].read_text(encoding="utf-8")
    assert "from composition.openapi_export import main" in m4_arch["export"].read_text(encoding="utf-8")


@given("the refactored Milestone 4 service and test modules", target_fixture="m4_mod_files")
def given_m4_mod_files() -> list[Path]:
    return [
        ROOT / "src/tenants/service.py",
        ROOT / "src/tenants/invitations.py",
        ROOT / "src/authn/federation.py",
        ROOT / "src/authn/federation_helpers.py",
        ROOT / "tests/test_core_foundation.py",
        ROOT / "tests/test_core_config_errors.py",
        ROOT / "packages/identity-client/tests/test_sdk_frontdoor.py",
        ROOT / "packages/identity-client/tests/test_sdk_webhooks.py",
    ]


@when("their line counts are measured")
def when_measure_lines(m4_mod_files: list[Path]) -> None:
    assert all(path.is_file() for path in m4_mod_files)


@then("every refactored file and extracted helper is strictly below 320 lines")
def then_below_320(m4_mod_files: list[Path]) -> None:
    for path in m4_mod_files:
        line_count = len(path.read_text(encoding="utf-8").splitlines())
        assert line_count < 320, f"{path} has {line_count} lines (must be < 320)"

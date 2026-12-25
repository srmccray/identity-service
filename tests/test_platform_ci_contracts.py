"""Blackbox consumer contract tests for platform-ci CLI and workflows (TASK-0083)."""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

from platform_ci.cli.main import main as platform_main

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import export_openapi  # noqa: E402

_SHA_RE = re.compile(r"srmccray/platform-ci[^\s'\"]*@([0-9a-f]{40})")


def test_repo_passes_platform_ci_cli_gates() -> None:
    assert platform_main(["invariants", "--all", "--repo-root", str(REPO_ROOT)]) == 0
    assert platform_main(["supply-chain", "--repo-root", str(REPO_ROOT)]) == 0
    assert platform_main(["specops-guard", "--check-graph", "--repo-root", str(REPO_ROOT)]) == 0
    assert (
        platform_main(
            ["lambda-smoke", "--handler-module", "lambda_handler:handler", "--default-test-env", "--check-oidc"]
        )
        == 0
    )


def test_build_docs_and_openapi_export_contract(tmp_path: Path) -> None:
    out_dir = tmp_path / "site"
    openapi_path = tmp_path / "openapi.json"
    export_openapi.main(["--out", str(openapi_path)])
    rc = platform_main(
        [
            "build-docs",
            "--docs-dir",
            str(REPO_ROOT / "docs"),
            "--out",
            str(out_dir),
            "--base-url",
            "/identity-service/",
            "--site-title",
            "Identity Service",
            "--openapi-file",
            str(openapi_path),
        ]
    )
    assert rc == 0
    assert "Identity Service" in (out_dir / "index.html").read_text(encoding="utf-8")
    assert (out_dir / "how-to" / "infra" / "index.html").is_file()
    openapi = json.loads((out_dir / "openapi.json").read_text(encoding="utf-8"))
    assert "/healthz" in openapi["paths"]


def test_dependency_audit_mutation_gate_and_aws_preflight_cli_contracts(tmp_path: Path) -> None:
    assert platform_main(["dependency-audit", "--cooldown-days", "7", "--json", "--repo-root", str(REPO_ROOT)]) == 0
    assert platform_main(["dependency-audit", "--cooldown-days", "2", "--repo-root", str(REPO_ROOT)]) != 0

    good_mut = tmp_path / "mut-good.txt"
    good_mut.write_text(
        "\n".join(
            [
                "src.audit.domain.x__mutmut_1: killed",
                "src.audit.domain.x__mutmut_2: killed",
                "src.audit.domain.x__mutmut_3: killed",
                "src.audit.domain.x__mutmut_4: killed",
                "src.audit.domain.x__mutmut_5: survived",
            ]
        ),
        encoding="utf-8",
    )
    empty_mut = tmp_path / "mut-empty.txt"
    empty_mut.write_text("", encoding="utf-8")
    assert platform_main(["mutation-gate", "--results-file", str(good_mut), "--min-score", "80", "--require-mutants"]) == 0
    assert platform_main(["mutation-gate", "--results-file", str(empty_mut), "--min-score", "80", "--require-mutants"]) != 0

    ok_diff = tmp_path / "ok.diff"
    ok_diff.write_text(
        "Stack IdentityServiceStack\nResources\n[+] AWS::SNS::TopicPolicy MonitoringAlertsTopicPolicy\n",
        encoding="utf-8",
    )
    bad_diff = tmp_path / "bad.diff"
    bad_diff.write_text(
        "Stack IdentityServiceStack\nResources\n[~] AWS::Lambda::Function ApiFunction\n"
        " └─ [~] FunctionName (requires replacement)\n",
        encoding="utf-8",
    )
    assert platform_main(["aws-preflight", "--check-diff-file", str(ok_diff), "--fail-on-replacement"]) == 0
    assert platform_main(["aws-preflight", "--check-diff-file", str(bad_diff), "--fail-on-replacement"]) != 0


def test_workflows_and_pyproject_pin_parity_and_quality_gates() -> None:
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    pyproject = tomllib.loads(pyproject_text)
    pinned_rev = pyproject["tool"]["uv"]["sources"]["platform-ci"]["rev"]
    assert re.fullmatch(r"[0-9a-f]{40}", pinned_rev)
    assert "mypy" in pyproject["tool"]

    workflow_dir = REPO_ROOT / ".github" / "workflows"
    for wf_name in ("ci.yml", "deploy.yml", "deploy-pages.yml", "canary.yml", "mutation.yml", "dependency-audit.yml"):
        wf_text = (workflow_dir / wf_name).read_text(encoding="utf-8")
        shas = _SHA_RE.findall(wf_text)
        assert shas, f"Expected platform-ci SHA pin in {wf_name}"
        assert set(shas) == {pinned_rev}, f"SHA drift in {wf_name}: {shas} != {pinned_rev}"

    ci_yml = (workflow_dir / "ci.yml").read_text(encoding="utf-8")
    deploy_yml = (workflow_dir / "deploy.yml").read_text(encoding="utf-8")
    mutation_yml = (workflow_dir / "mutation.yml").read_text(encoding="utf-8")
    dependabot = (REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")

    for required in ("uv run mypy", "pip-audit", "verify-lambda-container", "stage=staging"):
        assert required in ci_yml
    for required in ("smoke-base-url: https://auth.stephenmccray.com", "smoke-check-db: true", "smoke-check-oidc: true"):
        assert required in deploy_yml
    assert 'min-score: "80"' in mutation_yml
    assert dependabot.count("open-pull-requests-limit: 0") == 4

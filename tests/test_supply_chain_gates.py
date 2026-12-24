"""Workflow & config contract tests for P1 security and quality gates (TASK-0047..0049)."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_p1_quality_and_supply_chain_gates_configured() -> None:
    from platform_ci.scaffold import HOOK_TEMPLATES

    ci_yml = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    deploy_yml = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    mutation_yml = (REPO_ROOT / ".github" / "workflows" / "mutation.yml").read_text(encoding="utf-8")
    dependabot = (REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    pre_push = HOOK_TEMPLATES["pre-push"]
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    infra_pkg = (REPO_ROOT / "infra" / "package.json").read_text(encoding="utf-8")

    assert "[tool.mypy]" in pyproject
    assert "uv run mypy" in ci_yml
    assert "uv run mypy" in pre_push
    assert "pip-audit" in ci_yml
    assert "verify-lambda-container" in ci_yml
    assert "reusable-deploy-serverless.yml@" in deploy_yml
    assert "srmccray/platform-ci/.github/workflows/reusable-mutation.yml@" in mutation_yml
    assert 'min-score: "80"' in mutation_yml
    assert "cdk-nag" in infra_pkg

    for eco in ("github-actions", '"uv"', '"npm"', '"docker"'):
        assert eco in dependabot
    assert dependabot.count("open-pull-requests-limit: 0") == 4

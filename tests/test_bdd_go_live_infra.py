"""Executable pytest-bdd scenarios for US-0011 custom domain TLS & CI/CD go-live."""

from __future__ import annotations

import json
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenarios, then, when

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import bootstrap_ssm  # noqa: E402

scenarios("go_live_infra.feature")


@pytest.fixture
def go_live_bdd() -> dict[str, Any]:
    return {}


@given('the CDK stack composition in "infra/lib/identity-service-stack.ts" built from "@srmccray/platform-cdk"')
def given_cdk_sources(go_live_bdd: dict[str, Any]) -> None:
    go_live_bdd["stack_ts"] = (
        REPO_ROOT / "infra" / "lib" / "identity-service-stack.ts"
    ).read_text(encoding="utf-8")


@when("the stack configures custom domain support and IAM grants")
def when_run_cdk_node_tests(go_live_bdd: dict[str, Any]) -> None:
    res = subprocess.run(
        ["node", "--test", str(REPO_ROOT / "infra" / "tests" / "stack.test.mjs")],
        check=True,
        capture_output=True,
        text=True,
    )
    go_live_bdd["cdk_out"] = res.stdout


@then(
    'CloudFront accepts "domainNames" and an ACM certificate, optional Route 53 A/AAAA aliases '
    'are supported, Lambda is granted "ses:SendEmail", and zero secret values are embedded'
)
def then_cdk_custom_domain_verified(go_live_bdd: dict[str, Any]) -> None:
    # Distribution aliases, ACM certificate and Route 53 A/AAAA records come from
    # platform-cdk createEdgeRouting; infra/tests/cdk-template.test.ts asserts them
    # on the synthesized template.
    stack_ts: str = go_live_bdd["stack_ts"]
    assert 'from "@srmccray/platform-cdk"' in stack_ts
    for wiring in ("domainName: props.domainName", "hostedZoneId: props.hostedZoneId", "certificateArn: props.certificateArn"):
        assert wiring in stack_ts
    assert "allowSesSend: true" in stack_ts
    for forbidden in ("DATABASE_URL:", "ADMIN_API_KEY:", "ED25519_SIGNING_KEYS_JSON:", "GOOGLE_CLIENT_SECRET:", "SECRET_KEY:"):
        assert forbidden not in stack_ts
    assert "fail 0" in go_live_bdd["cdk_out"]


@given('the repository workspace with "packages/identity-client" and "lambda_handler.py"')
def given_workspace_files(go_live_bdd: dict[str, Any]) -> None:
    assert (REPO_ROOT / "packages" / "identity-client" / "pyproject.toml").is_file()
    assert (REPO_ROOT / "lambda_handler.py").is_file()
    go_live_bdd["dockerfile"] = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")


@when('"Dockerfile" and locked UV workspace configuration are validated')
def when_package_check(go_live_bdd: dict[str, Any]) -> None:
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "identity-client" in pyproject
    assert "workspace = true" in pyproject
    res = subprocess.run(
        ["uv", "export", "--frozen", "--no-dev", "--no-editable", "--no-emit-workspace"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    go_live_bdd["exported_reqs"] = res.stdout


@then(
    "third-party requirements are exported cleanly from the locked UV graph "
    'and workspace wheels are flagged for offline "--no-deps" installation without PyPI resolution'
)
def then_offline_packaging_verified(go_live_bdd: dict[str, Any]) -> None:
    dockerfile: str = go_live_bdd["dockerfile"]
    assert "--no-emit-workspace" in dockerfile
    assert "--require-hashes" in dockerfile
    assert "--no-deps ./packages/identity-client" in dockerfile
    assert "identity-client @ file://" not in go_live_bdd["exported_reqs"]


@given('".github/workflows/deploy.yml" and "scripts/bootstrap_ssm.py"')
def given_workflow_and_bootstrap(go_live_bdd: dict[str, Any]) -> None:
    ci_yml = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    deploy_yml = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    go_live_bdd["workflow"] = ci_yml + "\n" + deploy_yml


@when("CI/CD verification checks and dry-run SSM parameter generation execute")
def when_dry_run_ssm(go_live_bdd: dict[str, Any]) -> None:
    secret_db = f"postgresql+asyncpg://u:{secrets.token_hex(8)}@db.example/app"
    params = bootstrap_ssm.build_ssm_parameters(
        bootstrap_ssm.BootstrapConfig(database_url=secret_db)
    )
    go_live_bdd["secret_db"] = secret_db
    go_live_bdd["preview"] = bootstrap_ssm.apply_ssm_parameters(params, apply=False)


@then(
    "deployment is gated on tests, lockfile check, OpenAPI export, optional CDK deploy, "
    "Alembic upgrade, and safe AWS secret checks while SSM bootstrap redacts all secrets by default"
)
def then_workflow_and_bootstrap_verified(go_live_bdd: dict[str, Any]) -> None:
    wf: str = go_live_bdd["workflow"]
    for expected in (
        "uv lock --check",
        "uv run pytest",
        "export_openapi.py",
        "ENABLE_CDK_DEPLOY",
        "alembic upgrade head",
        "AWS_DEPLOY_ROLE_ARN",
    ):
        assert expected in wf
    preview = go_live_bdd["preview"]
    assert preview["applied"] is False
    assert go_live_bdd["secret_db"] not in json.dumps(preview)
    prefix = "/identity-service/prod"
    assert preview["parameters"][f"{prefix}/DATABASE_URL"].startswith("[REDACTED")

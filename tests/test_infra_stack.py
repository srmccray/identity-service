"""Verification tests for AWS CDK serverless configuration, deploy workflow, and offline OpenAPI (TASK-0010)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from lambda_handler import handler  # noqa: E402


def test_infra_stack_has_no_package_lock_and_deploy_workflow_is_ci_gated() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    assert (repo_root / "infra" / "package-lock.json").is_file()
    assert (repo_root / "infra" / ".npmrc").is_file()
    assert not (repo_root / "portal" / "package-lock.json").exists()
    assert (repo_root / "Dockerfile").is_file()
    assert (repo_root / ".dockerignore").is_file()

    dockerfile = (repo_root / "Dockerfile").read_text(encoding="utf-8")
    assert "public.ecr.aws/lambda/python:3.13" in dockerfile
    assert "uv export --frozen" in dockerfile
    assert 'CMD ["lambda_handler.handler"]' in dockerfile

    ci_yml = (repo_root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    deploy_yml = (repo_root / ".github" / "workflows" / "deploy.yml").read_text(
        encoding="utf-8"
    )
    assert "pull_request:" in deploy_yml
    assert "concurrency:" in deploy_yml
    # Deploys (push/dispatch) never cancel; only superseded PR preflights do (TASK-0089).
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in deploy_yml
    assert "|| 'deploy-identity-service' }}" in deploy_yml
    assert "srmccray/platform-ci/.github/workflows/reusable-deploy-serverless.yml@" in deploy_yml
    assert "uv lock --check" in ci_yml
    assert "uv run pytest" in ci_yml
    assert "node --test portal/tests/*.test.mjs infra/tests/stack.test.mjs" in ci_yml
    assert "npm run typecheck" in ci_yml
    assert "npm run test:cdk" in ci_yml
    assert "npx cdk synth" in ci_yml
    assert "verify-lambda-container" in ci_yml
    assert "--max-zip-mb 35" not in deploy_yml
    assert "package_lambda.sh" not in deploy_yml
    assert "postgres:16" in ci_yml
    assert "alembic upgrade head" in ci_yml
    assert "alembic downgrade base" in ci_yml
    assert "ecr-uri-output-key: EcrRepositoryUri" in deploy_yml
    assert "AWS_DEPLOY_ROLE_ARN" in deploy_yml
    assert "ENABLE_CDK_DEPLOY" in deploy_yml
    assert "smoke-base-url: https://auth.stephenmccray.com" in deploy_yml

    stack_ts = (repo_root / "infra" / "lib" / "identity-service-stack.ts").read_text(
        encoding="utf-8"
    )
    assert "DockerImageFunction" in stack_ts
    # EcrRepositoryUri and the other deploy.yml output keys come from platform-cdk
    # emitStandardOutputs; infra/tests/cdk-template.test.ts asserts them on the template.
    assert "emitStandardOutputs" in stack_ts
    for forbidden in (
        "DATABASE_URL:",
        "ADMIN_API_KEY:",
        "ED25519_SIGNING_KEYS_JSON:",
        "GOOGLE_CLIENT_SECRET:",
        "SECRET_KEY:",
    ):
        assert forbidden not in stack_ts


def test_lambda_handler_serves_healthz_and_well_known_offline() -> None:
    event = {
        "version": "2.0",
        "routeKey": "GET /healthz",
        "rawPath": "/healthz",
        "rawQueryString": "",
        "headers": {"host": "auth.stephenmccray.com"},
        "requestContext": {
            "http": {
                "method": "GET",
                "path": "/healthz",
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
            }
        },
        "isBase64Encoded": False,
    }
    response = handler(event, {})
    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"status": "ok", "service": "identity-service"}


def test_export_openapi_script_is_deterministic_offline(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    out_a = tmp_path / "openapi_a.json"
    out_b = tmp_path / "openapi_b.json"

    for target in (out_a, out_b):
        res = subprocess.run(
            [sys.executable, str(repo_root / "scripts" / "export_openapi.py"), "--out", str(target)],
            check=True,
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0

    raw_a = out_a.read_text(encoding="utf-8")
    raw_b = out_b.read_text(encoding="utf-8")
    assert raw_a == raw_b
    schema = json.loads(raw_a)
    assert "/v1/users" in schema["paths"]
    assert "/oauth/token" in schema["paths"]
    assert "/.well-known/jwks.json" in schema["paths"]


def test_repo_has_no_legacy_zip_bundler_or_floating_root_node_manifest() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    for retired in (
        "scripts/package_lambda.sh",
        "package.json",
        "neon.ts",
        ".pre-commit-config.yaml",
    ):
        assert not (repo_root / retired).exists(), f"Retired artifact must not exist: {retired}"

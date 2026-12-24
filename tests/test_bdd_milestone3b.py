"""BDD acceptance tests for Milestone 3b (US-0018, US-0019, US-0020)."""

from __future__ import annotations

from pathlib import Path

import httpx
from platform_ci.scaffold import HOOK_TEMPLATES, run_smoke_checks, validate_healthz
from platform_ci.specops_guard import evaluate_mutation_gate
from pytest_bdd import given, scenarios, then, when

ROOT = Path(__file__).resolve().parent.parent

scenarios("milestone3b.feature")


@given("the Milestone 3b smoke check script and deploy workflows", target_fixture="m3b_p0")
def given_m3b_p0() -> dict[str, str]:
    return {
        "deploy": (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8"),
        "pages": (ROOT / ".github/workflows/deploy-pages.yml").read_text(encoding="utf-8"),
        "infra_bin": (ROOT / "infra/bin/infra.ts").read_text(encoding="utf-8"),
        "pyproject": (ROOT / "pyproject.toml").read_text(encoding="utf-8"),
    }


@when("the smoke check options and workflow filters are inspected")
def when_inspect_p0(m3b_p0: dict[str, str]) -> None:
    assert m3b_p0["deploy"]
    assert m3b_p0["pages"]


@then("smoke checks default to checking database readiness with cold-start retries")
def then_smoke_checks_default_db() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if request.url.path == "/healthz":
            return httpx.Response(200, json={"status": "ok", "db": "ok"})
        if request.url.path == "/.well-known/jwks.json":
            return httpx.Response(200, json={"keys": [{"kty": "OKP", "crv": "Ed25519", "kid": "k1"}]})
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": "https://auth.example.com",
                    "jwks_uri": "https://auth.example.com/.well-known/jwks.json",
                    "authorization_endpoint": "https://auth.example.com/oauth/authorize",
                    "token_endpoint": "https://auth.example.com/oauth/token",
                },
            )
        return httpx.Response(200, text="<!doctype html><html><body><div id='app'></div></body></html>")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        ok, results = run_smoke_checks(
            "https://auth.example.com",
            check_db=True,
            check_oidc=True,
            retries=1,
            retry_delay=0.0,
            fetcher=lambda url, t: (
                (r := client.get(url, timeout=t)).status_code,
                dict(r.headers),
                r.text,
            ),
        )
    assert ok is True
    assert all(r.passed for r in results)
    assert any("check_db=true" in url for url in seen_urls)
    assert validate_healthz(200, '{"status":"ok","db":"error"}', require_db=True) is not None


@then("deploy workflows scope rollouts by changed paths while preserving manual dispatch")
def then_deploy_workflows_scoped(m3b_p0: dict[str, str]) -> None:
    assert "reusable-deploy-serverless.yml@" in m3b_p0["deploy"]
    assert "workflow_dispatch" in m3b_p0["deploy"]
    assert "docs/**" in m3b_p0["pages"]
    assert "workflow_dispatch" in m3b_p0["pages"]


@then("staging CDK synthesis and IAM simulation tooling are present")
def then_staging_and_iam_sim(m3b_p0: dict[str, str]) -> None:
    assert "stage" in m3b_p0["infra_bin"]
    assert "AWS_PREFLIGHT_ROLE_ARN" in m3b_p0["deploy"]
    assert "[tool.platform_ci.aws]" in m3b_p0["pyproject"]


@given("the repository quality configuration and security workflows", target_fixture="m3b_p1")
def given_m3b_p1() -> dict[str, str]:
    return {
        "pyproject": (ROOT / "pyproject.toml").read_text(encoding="utf-8"),
        "ci": (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"),
        "pre_push": HOOK_TEMPLATES["pre-push"],
        "mutation": (ROOT / ".github/workflows/mutation.yml").read_text(encoding="utf-8"),
        "deploy": (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8"),
        "cdk_pkg": (ROOT / "infra/package.json").read_text(encoding="utf-8"),
        "dependabot": (ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"),
    }


@when("typing, mutation, and supply-chain gates are inspected")
def when_inspect_p1(m3b_p1: dict[str, str]) -> None:
    assert m3b_p1["pyproject"]


@then("mypy is configured and wired into CI and pre-push")
def then_mypy_configured(m3b_p1: dict[str, str]) -> None:
    assert "[tool.mypy]" in m3b_p1["pyproject"]
    assert "mypy" in m3b_p1["ci"]
    assert "mypy" in m3b_p1["pre_push"]


@then("mutation testing enforces an 80 percent minimum kill score")
def then_mutation_score_enforced(m3b_p1: dict[str, str]) -> None:
    assert "reusable-mutation.yml@" in m3b_p1["mutation"]
    assert 'min-score: "80"' in m3b_p1["mutation"]
    passing = evaluate_mutation_gate(killed=8, survived=2, timeout=0, min_score=80.0)
    failing = evaluate_mutation_gate(killed=7, survived=3, timeout=0, min_score=80.0)
    assert passing.passed is True
    assert failing.passed is False


@then("pip-audit, Trivy, cdk-nag, and Dependabot are configured")
def then_supply_chain_gates(m3b_p1: dict[str, str]) -> None:
    assert "pip-audit" in m3b_p1["ci"]
    assert "verify-lambda-container" in m3b_p1["ci"]
    assert "cdk-nag" in m3b_p1["cdk_pkg"]
    for ecosystem in ("github-actions", "uv", "npm", "docker"):
        assert ecosystem in m3b_p1["dependabot"]


@given("the refactored modules, synthetic canary workflow, and AGENTS.md", target_fixture="m3b_p2")
def given_m3b_p2() -> dict[str, object]:
    modules = [
        ROOT / "src/authn/oidc_service.py",
        ROOT / "src/authn/oidc_clients.py",
        ROOT / "src/authn/session_service.py",
        ROOT / "src/authn/session_tokens.py",
        ROOT / "src/authn/google_service.py",
        ROOT / "src/authn/google_helpers.py",
        ROOT / "infra/lib/identity-service-stack.ts",
        ROOT / "infra/lib/edge-routing.ts",
    ]
    return {
        "line_counts": {str(m.relative_to(ROOT)): len(m.read_text(encoding="utf-8").splitlines()) for m in modules},
        "canary": (ROOT / ".github/workflows/canary.yml").read_text(encoding="utf-8"),
        "agents": (ROOT / "AGENTS.md").read_text(encoding="utf-8"),
        "how_to": (ROOT / "docs/how-to/infra/index.md").read_text(encoding="utf-8"),
        "reference": (ROOT / "docs/reference/infra/index.md").read_text(encoding="utf-8"),
    }


@when("file lengths, canary configuration, and governance invariants are checked")
def when_inspect_p2(m3b_p2: dict[str, object]) -> None:
    assert m3b_p2["line_counts"]


@then("every refactored core and infra module is strictly under 320 lines")
def then_modules_under_320(m3b_p2: dict[str, object]) -> None:
    counts = m3b_p2["line_counts"]
    assert isinstance(counts, dict)
    for rel_path, count in counts.items():
        assert count < 320, f"{rel_path} has {count} lines (expected <320)"


@then("the synthetic canary runs on a 6-hour schedule against production")
def then_canary_scheduled(m3b_p2: dict[str, object]) -> None:
    canary = str(m3b_p2["canary"])
    assert "*/6 * * *" in canary
    assert "workflow_dispatch" in canary
    assert "reusable-canary.yml@" in canary
    assert "https://auth.stephenmccray.com" in canary


@then("AGENTS.md and Diataxis infra docs codify small-PR and isolated infra cutovers")
def then_governance_documented(m3b_p2: dict[str, object]) -> None:
    agents = str(m3b_p2["agents"])
    how_to = str(m3b_p2["how_to"])
    reference = str(m3b_p2["reference"])
    assert "Small-PR & Isolated Infra Cutover Discipline" in agents
    assert "standalone infra PRs" in agents
    assert "PRD-0006" in how_to and "ADR-0019" in how_to
    assert "PRD-0006" in reference and "ADR-0019" in reference

---
id: '0017'
title: Offline-Workspace Lambda Packaging Script and Alembic + CDK CI/CD Pipeline
status: Complete
dependencies:
- TASK-0016
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0011
- ADR-0015
governing_prds:
- PRD-0003
governing_stories:
- US-0011
target_bc: infra
---

# TASK-0017: Offline-Workspace Lambda Packaging Script and Alembic + CDK CI/CD Pipeline

## Summary
Create `scripts/package_lambda.sh` (supporting `--check` and ARM64 container builds) to export locked third-party deps via `uv export --frozen --no-dev --no-editable --no-emit-workspace` and install `packages/identity-client` + root app with `--no-deps` so pip never attempts a PyPI lookup for the workspace package. Update `.github/workflows/deploy.yml` to run on PRs too, enforce `uv lock --check` + `package_lambda.sh --check`, run optional `cdk deploy`, run `alembic upgrade head` via SSM `DATABASE_URL`, roll out S3/Lambda/CloudFront safely when AWS secrets are configured, and verify `/healthz` + `/.well-known/jwks.json`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `bash scripts/package_lambda.sh --check` exits 0 locally and verifies all packaging prerequisites.
2. `.github/workflows/deploy.yml` includes PR verification, `uv lock --check`, `alembic upgrade head`, offline `--no-deps` workspace install, and a safe guard when `AWS_DEPLOY_ROLE_ARN` is unset.
3. `tests/test_infra_stack.py` and `tests/test_bdd_go_live_infra.py` pass cleanly.

## Acceptance Criteria

```gherkin
Scenario: Package ARM64 Lambda bundle resolving local identity-client workspace package without PyPI lookup
  Given the repository workspace with "packages/identity-client" and "lambda_handler.py"
  When "scripts/package_lambda.sh --check" validates the packaging configuration
  Then third-party requirements are exported cleanly from the locked UV graph and workspace wheels are flagged for offline "--no-deps" installation without PyPI resolution
```

## Hypothesis Invariant Properties
- Verified via deterministic OpenAPI export checks and packaging script validation invariants in `tests/test_infra_stack.py`.

## Mutation Testing Scope
- Workflow & shell packaging script verified via frontdoor checks (`tests/test_infra_stack.py`, `tests/test_bdd_go_live_infra.py`).

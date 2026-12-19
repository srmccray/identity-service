---
id: '0004'
title: Pre-Deploy Guardrails, Artifact & Migration Verification, and Release Hygiene
status: Shipped
shipped_date: 2026-12-18
created: 2026-12-18
target_persona: Devon, Priya
component: infra
---

# PRD-0004 — Pre-Deploy Guardrails, Artifact & Migration Verification, and Release Hygiene

## Who this is for

- **Devon (Serverless Platform & Security Operator)**: Needs pull request CI and local hooks to catch Lambda container packaging errors, CDK/CloudFormation bugs, PostgreSQL migration incompatibilities, and concurrent deploy races before code reaches `main`, plus reliable rollback on failed live smoke checks.
- **Priya (Downstream App Architect)**: Depends on `auth.stephenmccray.com` remaining healthy and predictable across continuous deployments as Milestone 2 introduces new migrations, Portal UI flows, and dependencies.

## What the person cannot do today

- PR checks only execute `scripts/package_lambda.sh --check` (checking 4 file paths), so container-only failures (`find: command not found` in `public.ecr.aws/lambda/python:3.13`, `rm: cannot remove '/opt/package': Device or resource busy` on bind mounts) only surface after merging to `main`.
- `infra/tests/stack.test.mjs` performs string matching on `.ts` source files without `tsc --noEmit`, `cdk synth`, or `aws-cdk-lib/assertions` `Template.fromStack(...)` verification, allowing CloudFormation `RouteSettings` casing, route dependency ordering, and IAM OIDC `sub` policy bugs to fail during `cdk deploy`.
- All Alembic tests run against `aiosqlite`, which ignores PostgreSQL `VARCHAR(32)` revision length limits (`alembic_version.version_num`) and SSL/unpooled connection semantics, letting broken migrations pass PR CI.
- GitHub `main` has no branch protection or rulesets (`404 Branch not protected`), `deploy.yml` has no `concurrency` group to serialize rollouts, and `ci.yml` `paths-filter` skips checks on `infra/**`, `portal/**`, and `alembic/**` changes.
- Local `.git/hooks/pre-commit` and `.git/hooks/pre-push` are not version-controlled and omit `ruff`, shell linting, `pytest`, Node tests, and conditional `infra` `tsc`/`cdk synth`, while post-deploy smoke checks only hit `/healthz` and `/.well-known/jwks.json` with no Lambda `live` alias rollback.
- SpecOps governance has drifted: `docs/project/user_stories/REGISTRY.md` omitted `US-0010`/`US-0011`, `US-0001`–`US-0006` still link to `product/accepted/prd-0001-...` instead of `product/shipped/`, `ALLOW_PASSWORD_AUTH`/`ALLOWED_EMAILS` lack a linked story/BDD specification, and `refined/` was under-buffered ahead of Milestone 2.

## What good looks like

### P0 — Pre-Merge Deploy Failure Prevention
1. **Real Lambda Container Build & Import Smoke Gate**: PR CI executes `scripts/package_lambda.sh` inside `public.ecr.aws/lambda/python:3.13`, runs an in-container `lambda_handler.handler` smoke invocation (offline `/healthz` + `/.well-known/jwks.json` or import check), and enforces a deployment zip size budget.
2. **CDK TypeScript Compile, Synth & CloudFormation Template Assertions**: `infra` runs `tsc --noEmit`, `cdk synth`, and `aws-cdk-lib/assertions` `Template.fromStack(...)` checks in PR CI, fulfilling `US-0006` Scenario 3.
3. **PostgreSQL 16 Alembic Migration CI Gate & Revision Invariants**: PR CI runs `alembic upgrade head` -> `downgrade base` -> `upgrade head` against a live PostgreSQL 16 service container, paired with pytest/Hypothesis checks asserting `len(revision) <= 32` and a single migration head.
4. **Concurrency Lock, Complete Path Filters & `main` Branch Protection**: `deploy.yml` serializes rollouts with `concurrency`, `ci.yml` covers `infra/**`, `portal/**`, `alembic/**`, and `.github/workflows/**` (plus `ruff`), and `main` branch protection is enforced and verified via script.

### P1 — Local Hook Parity & Post-Deploy Rollback Safety
5. **Version-Controlled Local Hooks & Preflight Parity**: `scripts/install_hooks.sh` installs unified `pre-commit` (`ruff`, `bash -n`/optional `shellcheck`, SpecOps health/security/anti-mock/backlog isolation) and `pre-push` (`uv lock --check`, `pytest`, Node tests, conditional `infra` `tsc`/`cdk synth`), mirrored in `specops.toml` `preflight`.
6. **Deep Post-Deploy Smoke Checks & Lambda `live` Alias Rollback**: CDK provisions a Lambda `live` alias updated after post-deploy checks on `/healthz`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/`, rolling back to the previous published version automatically if any check fails.

### P2 — SpecOps Portfolio Hygiene & Traceability
7. **Automated Registry & Relative Link Integrity Checks**: `scripts/ci_invariants.py` validates `REGISTRY.md` completeness and zero broken relative Markdown links under `docs/project/` in CI, and repairs stale `PRD-0001` links in `US-0001`–`US-0006`.
8. **Access-Policy Traceability & Diataxis Guardrails Docs**: Backfill BDD specification traceability for `ALLOW_PASSWORD_AUTH` / `ALLOWED_EMAILS` access-policy controls and document pre-deploy guardrails, hooks, branch protection, and rollback runbooks in `docs/how-to/infra/index.md` and `docs/reference/infra/index.md`.

## What this does not do

- Does not implement Milestone 2 feature scope (`PRD-0002`: shared workspaces, RBAC, passkeys/MFA, or M2M API keys).
- Does not change public OIDC/API authentication contracts or database schema tables beyond operational Lambda alias wiring.
- Does not replace external AWS account bootstrapping or manual secret provisioning (remains documented in `docs/how-to/infra/index.md`).

## Checkable Outcomes

1. PR CI builds the ARM64 Lambda zip inside `public.ecr.aws/lambda/python:3.13`, executes a smoke invocation of `lambda_handler.handler` inside the container returning HTTP `200`, and fails if the archive exceeds the configured size budget.
2. PR CI compiles `infra` via `tsc --noEmit`, runs `cdk synth` offline without AWS lookups, and passes `aws-cdk-lib/assertions` `Template.fromStack(...)` assertions covering API Gateway route throttling keys, dependencies, CloudFront behaviors, IAM policies, and zero hardcoded secrets.
3. PR CI runs `alembic upgrade head`, `alembic downgrade base`, and `alembic upgrade head` cleanly against a PostgreSQL 16 service container, and automated tests verify every Alembic revision ID is `<= 32` characters with exactly one migration head.
4. `.github/workflows/deploy.yml` configures a non-cancelling `concurrency` group, `.github/workflows/ci.yml` triggers checks for `infra/**`, `portal/**`, `alembic/**`, and `.github/workflows/**` plus `ruff`, and `scripts/verify_branch_protection.py` confirms or reports required status checks on `main`.
5. Running `scripts/install_hooks.sh` installs working `pre-commit` and `pre-push` hooks matching `specops.toml` preflight checks (`ruff`, `bash -n`, `uv lock --check`, `pytest`, Node tests, conditional `tsc`/`cdk synth`, and SpecOps invariants).
6. Post-deploy smoke verification validates `/healthz`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/` and promotes or rolls back the Lambda `live` alias automatically on failure.
7. `scripts/ci_invariants.py` fails on missing `REGISTRY.md` entries or broken relative Markdown links under `docs/project/` and passes cleanly after repairing `US-0001`–`US-0006` `PRD-0001` links.
8. Access-policy controls (`ALLOW_PASSWORD_AUTH`, `ALLOWED_EMAILS`) have linked SpecOps BDD traceability, Diataxis infra docs cover hooks/gates/rollback, and `uv run spec-ops docs build` succeeds.

## Linked User Stories

- [US-0012: Pre-Deploy Container Smoke, CDK Synthesis, and PostgreSQL Migration CI Gates](../../user_stories/accepted/us-0012-pre-deploy-container-cdk-synth-and-postgres-ci-gates.md)
- [US-0013: Local Preflight Hooks and Post-Deploy Lambda Alias Rollback Safety](../../user_stories/accepted/us-0013-local-preflight-hooks-and-post-deploy-rollback-safety.md)
- [US-0014: SpecOps Portfolio Hygiene and Access-Policy Traceability](../../user_stories/accepted/us-0014-specops-portfolio-hygiene-and-access-policy-traceability.md)

## Implementing Backlog Tasks

- `TASK-0019`: Lambda Container Build and Handler Import Smoke Gate (`infra`)
- `TASK-0020`: CDK TypeScript Compile, Synth, and CloudFormation Template Assertions (`infra`)
- `TASK-0021`: PostgreSQL Alembic Migration CI Gate and Revision Invariants (`core`)
- `TASK-0022`: Workflow Concurrency, Path Filters, and `main` Branch Protection (`infra`)
- `TASK-0023`: Local Git Hooks, Preflight Parity, and Ruff/ShellCheck Gates (`infra`)
- `TASK-0024`: Deep Post-Deploy Smoke Checks and Lambda Alias Rollback (`infra`)
- `TASK-0025`: SpecOps Registry and Link Integrity CI Checks and PRD Link Repair (`core`)
- `TASK-0026`: Access-Policy Spec Traceability and Guardrails Diataxis Documentation (`core`)

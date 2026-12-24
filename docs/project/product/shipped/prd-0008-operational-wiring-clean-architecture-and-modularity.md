---
id: '0008'
title: Operational Wiring Verification, Acyclic DDD Composition Root & Modularity Hygiene
status: Shipped
created: 2026-12-19
shipped_date: 2026-12-19
target_persona: Devon, Sam
component: core
---

# PRD-0008 — Operational Wiring Verification, Acyclic DDD Composition Root & Modularity Hygiene

## Who this is for

- **Devon (Serverless Platform & Security Operator)**: Wants every scheduled workflow verified live before its first cron run, a CDK-managed read-only OIDC role for PR `cdk diff` + IAM simulation, and zero cyclic architecture violations.
- **Sam (Supply-Chain & Dependency Security Steward)**: Wants `dependency-audit.yml` and `mutation.yml` proven green end-to-end and every source/test module comfortably below the 400-line warning threshold.

## What the person cannot do today

- `canary.yml`, `mutation.yml`, and `dependency-audit.yml` have never executed via `workflow_dispatch` on `main`.
- PR `aws-preflight` skips because CDK does not yet provision a least-privilege read-only `GitHubActionsPreflightRole` (`PreflightRoleArn`).
- `uv run spec-ops health --architecture` reports 5 `core <-> <bc>` cycles because the FastAPI composition root (`app.py`, `milestone2_wiring.py`, `openapi_export.py`) resides inside `src/core/`.
- `uv run spec-ops health --modularity` flags 4 Danger Zone files (`src/tenants/service.py` 367, `tests/test_core_foundation.py` 358, `packages/identity-client/tests/test_sdk_frontdoor.py` 356, `src/authn/federation.py` 351).

## What good looks like

### P0 — Operational Wiring & Live Schedule Verification (`US-0024`)
1. **Dry-Run & Harden Scheduled Workflows**: Trigger `workflow_dispatch` on `canary.yml`, `mutation.yml`, and `dependency-audit.yml`, resolve any workflow/runtime failure (and confirm `>=80%` mutation score on core domain modules), so all 3 scheduled checks pass cleanly on `main`.
2. **CDK Read-Only `GitHubActionsPreflightRole` & Optional Ops Wiring**: Add a least-privilege read-only `GitHubActionsPreflightRole` (exporting `PreflightRoleArn`) in `infra/lib/deploy-role.ts` with CDK assertions and `cdk-nag` compliance (isolated infra PR), and document wiring `AWS_PREFLIGHT_ROLE_ARN`, `SES_SOURCE_EMAIL`, and `ALERT_EMAIL`.

### P1 — Acyclic DDD Architecture & Zero Danger-Zone Files (`US-0025`)
3. **Extract Dedicated Composition Root (`src/composition/`)**: Move `app.py`, `milestone2_wiring.py`, and `openapi_export.py` from `src/core/` into `src/composition/` (updating `pyproject.toml`, `Dockerfile`, `lambda_handler.py`, scripts, tests, and docs) so `uv run spec-ops health --architecture` reports **0 cycles** and **0 violations**.
4. **Decompose Modularity Danger-Zone Files (<320 lines)**: Split `src/tenants/service.py`, `src/authn/federation.py`, `tests/test_core_foundation.py`, and `packages/identity-client/tests/test_sdk_frontdoor.py` into focused modules below 320 lines so `uv run spec-ops health --modularity` reports **0 Danger Zone files**.
5. **Milestone 4 Docs & BDD Capstone**: Update Diataxis docs and `README.md` for `src/composition/` and `PreflightRoleArn`, and add `tests/milestone4.feature` + `tests/test_bdd_milestone4.py`.

## What this does not do

- Does **not** implement the deferred functional items from the Milestone 3c audit: automatic EventBridge webhook dispatcher, password-signup email verification flow, per-account brute-force lockout, or scheduled expired-row DB pruning.
- Does **not** grant write permissions to `GitHubActionsPreflightRole` or alter end-user auth/OIDC API contracts.

## Checkable Outcomes

1. `canary.yml`, `mutation.yml`, and `dependency-audit.yml` each complete with `conclusion: success` via `workflow_dispatch` on `main`.
2. CDK synthesizes a read-only `GitHubActionsPreflightRole` outputting `PreflightRoleArn`, passing `cdk-nag` and CDK assertions with zero CloudFormation replacements to existing prod resources.
3. `uv run spec-ops health --architecture` exits `0` with **0 cycles** and **0 boundary violations**.
4. `uv run spec-ops health --modularity` reports **0 Danger Zone files** (all 4 target files strictly `<320` lines).
5. All Milestone 4 BDD scenarios in `tests/milestone4.feature` pass cleanly and Diataxis docs build with zero broken links.

## Implementing Backlog Tasks

- `TASK-0060`, `TASK-0061`, `TASK-0062`, `TASK-0063`, `TASK-0064`

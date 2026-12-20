# ADR-0021: Dedicated Composition Root, Read-Only AWS Preflight Role, and Verified Schedules

## Status
Accepted

## Date
2026-12-19

## Context
Extends [ADR-0002](adr-0002-modular-file-length-limits-anti-rot.md), [ADR-0007](adr-0007-domain-driven-design-and-bounded-contexts.md), and [ADR-0019](adr-0019-aws-preflight-path-scoped-deploys-and-autonomous-gates.md).

A post-Milestone 3c SpecOps audit surfaced three low-risk hygiene and operational wiring items worth closing before handing off to downstream consumer integration:

1. **5 cyclic `core <-> <bc>` architecture dependencies**: `uv run spec-ops health --architecture` flags cycles between `core` and `audit`, `authn`, `authz`, `identity`, and `tenants` solely because the FastAPI composition root (`src/core/app.py`, `src/core/milestone2_wiring.py`, `src/core/openapi_export.py`) lives inside `src/core/` alongside shared-kernel primitives imported by every bounded context.
2. **4 modularity Danger Zone files (`351–367` lines)**: `uv run spec-ops health --modularity` flags `src/tenants/service.py` (367), `tests/test_core_foundation.py` (358), `packages/identity-client/tests/test_sdk_frontdoor.py` (356), and `src/authn/federation.py` (351).
3. **Unexercised scheduled workflows & optional AWS preflight role**: `canary.yml`, `mutation.yml`, and `dependency-audit.yml` have not yet been dry-run via `workflow_dispatch`, and PR `aws-preflight` skips because CDK does not yet provision a read-only OIDC role (`GitHubActionsPreflightRole` / `PreflightRoleArn`). Optional production vars (`SES_SOURCE_EMAIL`, `ALERT_EMAIL`, `AWS_PREFLIGHT_ROLE_ARN`) should also be documented clearly in the live wiring checklist.

## Decision
1. **Dedicated Composition Root (`src/composition/`)**: Move `app.py`, `milestone2_wiring.py`, and `openapi_export.py` out of `src/core/` into `src/composition/` so imports form a strict acyclic DAG (`composition -> {audit, authn, authz, identity, tenants} -> core`). Keep lightweight re-exports in `src/core/app.py` / `src/core/openapi_export.py` only if needed—prefer clean updates across callers and `lambda_handler.py` so `uv run spec-ops health --architecture` reports **0 cycles**—and wire `spec-ops health --architecture` into CI/preflight.
2. **Zero Modularity Danger-Zone Files**: Split `src/tenants/service.py`, `src/authn/federation.py`, `tests/test_core_foundation.py`, and `packages/identity-client/tests/test_sdk_frontdoor.py` into cohesive modules below 320 lines each so `uv run spec-ops health --modularity` reports **0 Danger Zone files**.
3. **CDK Read-Only AWS Preflight Role & Live Schedule Dry-Runs**: Add a least-privilege read-only `GitHubActionsPreflightRole` (`PreflightRoleArn` stack output) in `infra/lib/deploy-role.ts` (isolated in its own infra PR per AGENTS.md invariant #4), dry-run `canary.yml`, `mutation.yml`, and `dependency-audit.yml` via `workflow_dispatch` fixing any runtime issue, and document wiring `AWS_PREFLIGHT_ROLE_ARN`, `SES_SOURCE_EMAIL`, and `ALERT_EMAIL`.

## Consequences
- **Positive**: Restores a strictly acyclic DDD dependency graph verified by `spec-ops health --architecture`; eliminates modularity watch-zone files; proves all 3 scheduled workflows work live before their first cron fire; makes enabling live PR `cdk diff` + IAM simulation a single stack output copy.
- **Negative**: Requires a small mechanical import update across `tests/`, `scripts/`, and `lambda_handler.py` when moving the composition root to `src/composition/`.

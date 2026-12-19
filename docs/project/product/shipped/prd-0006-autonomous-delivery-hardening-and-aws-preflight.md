---
id: '0006'
title: Autonomous Delivery Hardening, AWS Preflight & Quality Gates
status: Shipped
shipped_date: 2026-12-19
created: 2026-12-19
target_persona: Devon, Priya
component: infra
---

# PRD-0006 — Autonomous Delivery Hardening, AWS Preflight & Quality Gates

## Who this is for

- **Devon (Serverless Platform & Security Operator)**: Wants zero surprise post-merge AWS deploy failures, no wasted production deploys on docs-only merges, real DB/SSM smoke verification before promoting `live`, automated typing/mutation/supply-chain gates, and proactive alerting between deploys.
- **Priya (Downstream App Architect)**: Relies on `auth.stephenmccray.com` staying continuously available and cleanly maintainable as autonomous agents ship future features.

## What the person cannot do today

- `scripts/smoke_check.py` checks `/healthz` without `?check_db=true`, so SSM parameter, IAM, or PostgreSQL connection regressions still pass smoke checks and promote Lambda `live`.
- Merging docs-only PRs (such as Milestone 3 backlog closeout PR #12) still triggers a full 6-minute AWS production deploy (`cdk deploy`, Docker build, ECR push, new Lambda version, and CloudFront `/*` invalidation), creating unnecessary churn and consuming the 10-image ECR retention history.
- PR CI stops at the AWS control-plane boundary: CloudFormation resource replacements and IAM permissions (such as PR #10's `AccessDeniedException` on `lambda:UpdateFunctionCode --image-uri`) execute for the first time in production on `main`.
- `ruff` runs in CI, but no static type checker (`mypy`/`pyright`), automated `mutmut` mutation gate (required >=80% by ADR-0009), `pip-audit`, `cdk-nag`, container CVE scan, or Dependabot configuration is enforced.
- Four core modules sit close to the 400-line proactive refactoring threshold (`src/authn/oidc_service.py` at 398 lines, `src/authn/session_service.py` at 388, `src/authn/google_service.py` at 387, `infra/lib/identity-service-stack.ts` at 370), large multi-track PRs increase rollback blast radius, and there is no scheduled synthetic canary detecting silent external outages between deployments.

## What good looks like

### P0 — Close Production-Only Blind Spots (`US-0018`)
1. **DB & SSM-Aware Post-Deploy Smoke Checks**: Upgrade `scripts/smoke_check.py` to verify `/healthz?check_db=true` with cold-start resilient timeout and retry backoff before promoting or keeping the Lambda `live` alias.
2. **Path-Scoped `deploy.yml` & `deploy-pages.yml` Workflows**: Add `dorny/paths-filter@v4` inside `deploy.yml` (and `deploy-pages.yml`) so docs-only merges skip AWS rollout completely, while CDK (`infra/**`), Alembic (`alembic/**`), Portal (`portal/**`), and Lambda (`src/**`, `packages/**`, `Dockerfile`, `uv.lock`) deploy selectively—with `workflow_dispatch` supporting a full deploy override.
3. **PR-Time AWS Preflight (`cdk diff`, IAM Policy Simulation & Staging Stack)**: Add a PR preflight check (read-only OIDC role) running `cdk diff` (highlighting CloudFormation replacements) and `scripts/simulate_deploy_iam.py` (`aws iam simulate-principal-policy` covering every action `deploy.yml` executes), plus multi-stage CDK support (`IdentityServiceStack-staging`) for optional pre-prod verification.

### P1 — Close Code, Security & Contract Gaps (`US-0019`)
4. **Strict Static Type Checking (`mypy`) Gate**: Configure `mypy` (dev-only) across `src/`, `packages/`, and `scripts/` and enforce it in `ci.yml`, `pre-push`, and `specops.toml`.
5. **Automated Mutation Testing (`mutmut`) Gate**: Add a scheduled and PR-changed-domain-module `mutmut` CI check verifying >=80% mutant kill score on core domain modules (turning ADR-0009 into an enforced gate).
6. **Supply-Chain & IaC Security Gates**: Enforce `pip-audit` on `uv.lock`, `cdk-nag` assertions in `infra/tests/cdk-template.test.ts`, High/Critical container CVE scanning on the built Lambda image, and `.github/dependabot.yml` for Actions, Python, Node (`infra/`), and Docker base images.

### P2 — Process, Maintainability & Observability Hygiene (`US-0020`)
7. **Proactive Modular Decomposition (<400 lines)**: Decompose `src/authn/oidc_service.py`, `src/authn/session_service.py`, `src/authn/google_service.py`, and `infra/lib/identity-service-stack.ts` into focused single-responsibility modules well under 300 lines each with zero behavior changes.
8. **Scheduled Synthetic Production Canary**: Add `.github/workflows/canary.yml` running on a schedule (and `workflow_dispatch`) to probe `/healthz?check_db=true`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/` on `https://auth.stephenmccray.com`.
9. **Small-PR Governance, Docs & Capstone BDD Verification**: Codify small-PR / isolated-infra cutover rules in `AGENTS.md` and Diataxis docs, add `pytest-bdd` coverage for `US-0018`–`US-0020`, and verify all Milestone 3b gates cleanly.

## What this does not do

- Does not add new end-user identity/OIDC product features beyond reliability, security, and delivery guardrails.
- Does not migrate off AWS Lambda serverless infrastructure (remains CloudFront + S3 + HTTP API + ARM64 Lambda Container Images per ADR-0015 and ADR-0018).
- Does not hardcode AWS credentials or grant write permissions to read-only PR preflight roles.

## Checkable Outcomes

1. `scripts/smoke_check.py` verifies `/healthz?check_db=true`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and `/` with configurable cold-start timeout and fails if DB/SSM readiness is unhealthy.
2. Merging a docs-only PR skips `cdk deploy`, Alembic, S3 sync, ECR push, and CloudFront invalidation in `deploy.yml`, while `workflow_dispatch` supports full deployment.
3. `infra/bin/infra.ts` supports `-c stage=staging` (`IdentityServiceStack-staging`) and `scripts/simulate_deploy_iam.py` enumerates every AWS action required by `deploy.yml` for PR IAM simulation alongside `cdk diff` replacement detection.
4. `mypy` runs cleanly across `src/`, `packages/`, and `scripts/` in CI and local preflight.
5. An automated `mutmut` workflow enforces >=80% mutant kill score on target domain modules.
6. `pip-audit`, `cdk-nag`, container CVE scanning, and `.github/dependabot.yml` are active and passing.
7. `oidc_service.py`, `session_service.py`, `google_service.py`, and `identity-service-stack.ts` are all comfortably below 320 lines with 100% passing tests.
8. `.github/workflows/canary.yml` runs on a cron schedule checking live production health including DB/SSM readiness.
9. `AGENTS.md`, Diataxis docs, and `pytest-bdd` scenarios cover `US-0018`–`US-0020` cleanly.

## Linked User Stories

- [US-0018: AWS Preflight, Path-Scoped Deploys, and DB-Aware Smoke Checks](../../user_stories/accepted/us-0018-aws-preflight-path-scoped-deploys-and-db-smoke-checks.md)
- [US-0019: Static Typing, Mutation Enforcement, and Supply-Chain Security Gates](../../user_stories/accepted/us-0019-static-typing-mutation-enforcement-and-supply-chain-gates.md)
- [US-0020: Proactive Refactoring, Synthetic Canary, and Small-PR Governance](../../user_stories/accepted/us-0020-proactive-refactoring-synthetic-canary-and-small-pr-governance.md)

## Implementing Backlog Tasks

- `TASK-0044`: DB & SSM-Aware Smoke Checks and Cold-Start Resilience (`infra`)
- `TASK-0045`: Path-Scoped Deploy and GitHub Pages Workflows (`infra`)
- `TASK-0046`: PR `cdk diff`, IAM Policy Simulator, and Multi-Stage Staging Stack (`infra`)
- `TASK-0047`: Strict `mypy` Static Type Checking Gate (`core`)
- `TASK-0048`: Automated `mutmut` Mutation Testing CI Gate (`core`)
- `TASK-0049`: Supply-Chain `pip-audit`, `cdk-nag`, Container CVE Scan & Dependabot (`infra`)
- `TASK-0050`: Proactive Modular Decomposition of Near-Limit Modules (`core`)
- `TASK-0051`: Scheduled Production Synthetic Canary Workflow (`infra`)
- `TASK-0052`: Small-PR Governance, Hardening Diataxis Docs & M3b BDD Capstone (`core`)

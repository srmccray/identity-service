# ADR-0019: AWS Preflight Verification, Path-Scoped Deploys, and Enforced Autonomous Quality Gates

## Status
Accepted

## Date
2026-12-19

## Context
Milestones 1c (ADR-0017) and 3 (ADR-0018) eliminated container-build, CDK synthesis, PostgreSQL migration, and browser E2E blind spots, bringing recent CI pass rates to 38/40 runs. However, the Milestone 3 rollout highlighted the remaining gap:
- PR CI stopped at the AWS control-plane boundary, so `lambda:UpdateFunctionCode --image-uri` failed in production on `main` (run `50531084666`) due to a missing ECR repository policy for `lambda.amazonaws.com` and missing deploy-role repo-policy actions.
- Docs-only merges (e.g., backlog closeout PR #12) still triggered full 6-minute AWS deployments, consuming ECR image history and creating avoidable alert noise.
- Post-deploy smoke checks hit `/healthz` without `?check_db=true`, leaving SSM, IAM, and PostgreSQL connectivity unverified before keeping the `live` alias.
- Several repository quality invariants lacked automated CI enforcement: static type checking (`mypy`), mutation score verification (`mutmut` >=80% per ADR-0009), supply-chain/IaC scanning (`pip-audit`, `cdk-nag`, container CVE scan, Dependabot), proactive refactoring of modules approaching 400 lines, and scheduled synthetic production monitoring.

## Decision
We adopt **Autonomous Delivery Hardening** across AWS preflight, workflow scoping, quality enforcement, and operational governance:
1. **DB & SSM-Aware Smoke Verification**: `scripts/smoke_check.py` must verify `/healthz?check_db=true` with cold-start resilient timeouts and retries before confirming a `live` alias promotion.
2. **Path-Scoped Deployments**: `deploy.yml` and `deploy-pages.yml` gate AWS and docs stages using `dorny/paths-filter@v4`, skipping production deploys on docs-only merges while retaining a `workflow_dispatch` full-deploy option.
3. **PR-Time AWS Preflight & Staging Support**: Infra PRs run read-only `cdk diff` replacement checks and `scripts/simulate_deploy_iam.py` (`aws iam simulate-principal-policy` covering every action invoked by `deploy.yml`), and `infra/bin/infra.ts` supports multi-stage deployment (`<stage>` e.g. `IdentityServiceStack-staging`).
4. **Enforced Static Typing, Mutation & Supply-Chain Gates**: CI enforces `mypy` across `src/`, `packages/`, and `scripts/`, scheduled/changed-module `mutmut` (>=80% kill score), `pip-audit` on `uv.lock`, `cdk-nag` in CDK tests, High/Critical container CVE scanning, and `.github/dependabot.yml`.
5. **Small-PR Cutover Governance, Modularity & Synthetic Canary**: Isolate `infra/**` runtime cutovers in dedicated PRs separate from feature batches, keep core modules comfortably below 320–400 lines, and run a scheduled synthetic canary workflow probing live production health including `?check_db=true`.

## Consequences
- **Positive**: Catches AWS IAM/ECR/CloudFormation drift before merge; eliminates needless production churn on docs PRs; verifies real DB/SSM connectivity on every deploy and on a recurring schedule; turns typing, mutation, and supply-chain standards into enforced automated gates.
- **Negative**: Requires provisioning an optional read-only AWS OIDC preflight role (for live `cdk diff` and IAM simulation in PRs) and adds modest CI runtime for `mypy`, `pip-audit`, CVE scanning, and scheduled `mutmut` runs.

---
title: "AWS CDK Serverless Infrastructure & Production Go-Live Runbook"
bounded_context: "infra"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0005, PRD-0010, PRD-0011"
governing_story: "US-0011, US-0012, US-0013, US-0014, US-0015, US-0032, US-0033, US-0034"
---

# AWS CDK Serverless Infrastructure & Go-Live Runbook (`auth.stephenmccray.com`)

Deploy `https://auth.stephenmccray.com` on AWS CloudFront, S3 (OAC), HTTP API Gateway, and ARM64 Python 3.13 Lambda Container Images (`FastAPI + Mangum`, ECR) with PostgreSQL, AWS SES, pre-deploy CI/CD guardrails, and automatic `live` alias rollback.

## 1. Managed PostgreSQL & AWS Account Prerequisites

1. **Provision PostgreSQL** (e.g., Neon serverless Postgres or AWS RDS) and capture the asyncpg connection string (`postgresql+asyncpg://...`). Lambda uses `USE_NULL_POOL=true` cleanly with pooled serverless Postgres.
2. **Verify AWS Region (`us-east-1`) Prerequisites:**
   - Bootstrap CDK once: `cd infra && npm ci --ignore-scripts && npx cdk bootstrap`
   - Ensure GitHub Actions OIDC provider `token.actions.githubusercontent.com` exists in IAM.
   - Verify sender domain `stephenmccray.com` (e.g., `noreply@stephenmccray.com`) in AWS SES.

## 2. Install Local Git Hooks & Preflight Parity

Install the version-controlled `pre-commit` and `pre-push` hooks so local checks mirror CI before pushing:

```bash
uv run platform-ci hooks install --repo .
uv run platform-ci hooks --check --repo .
```

- **`pre-commit`** enforces backlog isolation (ADR-0005), `uv lock --check` + `infra/package-lock.json` sync (ADR-0011, ADR-0020), `bash -n` (plus `shellcheck` if installed) on staged shell scripts, locked `uv run ruff check` on staged Python files, anti-mock test audit (ADR-0003), secret scanning on staged non-lockfile files (ADR-0012), and `uv run spec-ops health` (ADR-0002).
- **`pre-push`** runs `uv lock --check`, `infra/package-lock.json` presence, `uv run spec-ops health`, `uv run platform-ci invariants --all && uv run platform-ci supply-chain`, locked `uv run mypy src packages/identity-client/src scripts`, `bash -n` on scripts, `uv run pytest`, Node portal/infra tests, and conditional `infra` `tsc --noEmit` + `cdk-template.test.ts` + `cdk synth --quiet` when `infra/` changes (or `FORCE_INFRA_CHECKS=1`).

## 3. Choose Custom Domain & ACM TLS Strategy (platform-cdk `createEdgeRouting`)

- **Option A — DNS hosted in AWS Route 53:** Pass your `hostedZoneId` (`-c hostedZoneId=Z...` or `HOSTED_ZONE_ID` GitHub repo variable). CDK provisions a DNS-validated ACM certificate in `us-east-1`, attaches `auth.stephenmccray.com` to CloudFront, and creates `A` + `AAAA` Alias records automatically.
- **Option B — External DNS (Cloudflare / registrar):** Request an ACM certificate in `us-east-1` for `auth.stephenmccray.com`, complete DNS CNAME validation, then pass its ARN (`-c certificateArn=arn:aws:acm:...` or `ACM_CERTIFICATE_ARN` variable). Point `auth.stephenmccray.com` CNAME to the `DistributionDomainName` output.

## 4. Bootstrap SSM `SecureString` Secrets

Never embed secrets in Lambda environment variables, CDK templates, or GitHub commits (ADR-0015). Preview safely first, then apply:

```bash
uv run python scripts/bootstrap_ssm.py --dry-run \
  --database-url "postgresql+asyncpg://..." \
  --google-client-id "<google-client-id>" \
  --google-client-secret "<google-client-secret>" \
  --ses-source-email "noreply@stephenmccray.com"

# Repeat with --apply when ready to write /identity-service/prod/* SecureStrings
```

## 5. Initial CDK Deploy, Pre-Deploy PR Gates & Branch Protection

```bash
cd infra
npm ci --ignore-scripts
npm audit --audit-level=high
npm test               # Node source tests + tsc --noEmit + Template.fromStack assertions
npx cdk synth --quiet  # Writes template to infra/.cdk.out/
npx cdk deploy -c hostedZoneId=Z... -c sesSourceEmail=noreply@stephenmccray.com
```

Verify or enforce required status checks on `main` (requires GitHub admin permissions for `--apply`):

```bash
uv run platform-ci branch-protection --check
# To configure required checks:
uv run platform-ci branch-protection --apply
```

Required checks:
- `SpecOps Invariant & Health Check` (`ci.yml`: file limits, numbering, registry completeness, relative links, `ruff`, `pytest`, Node/CDK checks on `infra/**`/`portal/**` changes)
- `Test & SpecOps Gate` (`ci.yml`: lockfile check, `pytest --ignore=tests/e2e`, all `portal/tests/*.test.mjs` + infra Node tests, `tsc --noEmit`, `cdk-template.test.ts`, offline `cdk synth`, OpenAPI export, ARM64 `Dockerfile` build with `--provenance=false` + `platform-ci lambda-smoke`)
- `PostgreSQL Alembic Migration Gate` (`ci.yml`: Postgres 16 `alembic upgrade head` -> `downgrade base` -> `upgrade head` + revision invariants)

## 6. Post-Deploy Smoke Checks, Path-Scoped Deploys, Preflight & Rollback

Milestone 3 migrates Lambda from zip packaging to ARM64 container images (`Dockerfile`, ECR repository `identity-service-api` retaining the latest 10 images) under **ADR-0018**. Because AWS cannot change `PackageType` in-place from `Zip` to `Image`, CDK deploys the container function as `identity-service-api-img` and switches API Gateway cleanly with zero downtime. `deploy.yml` delegates to SHA-pinned `srmccray/platform-ci/.github/workflows/reusable-deploy-serverless.yml` (`BUILDX_NO_DEFAULT_ATTESTATIONS=1` and `--provenance=false`) so pushed images remain Lambda-compatible.

Milestone 3b (**PRD-0006**, **ADR-0019**) hardens delivery and post-deploy verification:

- **Path-scoped deployments**: `reusable-deploy-serverless.yml` uses `dorny/paths-filter@v4` (`infra`, `alembic`, `portal`, `runtime`) so docs-only merges skip AWS rollout completely (`workflow_dispatch` forces a full deploy). `deploy-pages.yml` triggers only on `docs/**`, `src/**`, `scripts/export_openapi.py`, and `.github/workflows/deploy-pages.yml`.
- **Deep DB/SSM smoke checks & synthetic canary**: Every rollout and the 6-hourly `.github/workflows/canary.yml` workflow execute:

```bash
uv run platform-ci smoke-check --base-url "https://auth.stephenmccray.com" --check-db --check-oidc --retries 3 --retry-delay 5 --timeout 20
```

  This verifies `/healthz?check_db=true` (omit `--check-db` only during offline/diagnostic runs), `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/` HTML. If any check fails after deploy, `reusable-deploy-serverless.yml` automatically restores the `live` alias to the previous version and exits non-zero.
- **Staging CDK synthesis & PR AWS preflight**: Synthesize an isolated staging stack with `npx cdk synth -c stage=staging` (`IdentityServiceStack-staging`, leaving `prod` names unchanged). `IdentityServiceStack` provisions a least-privilege read-only `GitHubActionsPreflightRole` (`identity-service-preflight`) and exports `PreflightRoleArn` (Milestone 4, **ADR-0021**). To enable live PR `cdk diff` and IAM simulation on PRs touching `infra/`, set the `AWS_PREFLIGHT_ROLE_ARN` GitHub secret to the `PreflightRoleArn` CloudFormation output. Optional repository variables/env fallbacks `SES_SOURCE_EMAIL` and `ALERT_EMAIL` wire SES sending and CloudWatch alarm email subscriptions without changing defaults when unset.
- **Acyclic composition root (`src/composition/`)**: FastAPI assembly (`composition.app`), Milestone 2 wiring (`composition.milestone2_wiring`), and offline OpenAPI export (`composition.openapi_export`) live in `src/composition/` rather than `src/core/`, eliminating all `core <-> <bc>` cycles enforced by `uv run spec-ops health --architecture` in `pre-push` and `ci.yml`.
- **Quality & supply-chain gates**: `ci.yml` runs locked `uv run mypy`, full runtime+dev `uv run pip-audit`, `npm ci --ignore-scripts` + `npm audit --audit-level=high`, `uv run platform-ci supply-chain`, and digest-pinned Trivy container CVE scanning (`CRITICAL`, `--ignore-unfixed`) via `verify-lambda-container`; `infra/tests/cdk-template.test.ts` runs `cdk-nag` `AwsSolutionsChecks`; `.github/workflows/mutation.yml` enforces >=80% `mutmut` kill score weekly/on-demand via `platform-ci mutation-gate`. Automated version-bump bot PRs are disabled in `.github/dependabot.yml` (`open-pull-requests-limit: 0`) in favor of periodic human-reviewed updates via `.github/workflows/dependency-audit.yml` — see [Periodic Dependency Review Runbook](dependency-review.md).
- **Small-PR & isolated infra cutovers**: Keep PRs narrowly scoped to a single milestone slice and isolate breaking AWS infrastructure cutovers into standalone PRs separate from application code changes.

To roll back manually to a known-good version:

```bash
aws lambda list-versions-by-function --function-name identity-service-api-img
aws lambda update-alias --function-name identity-service-api-img --name live --function-version <prev-version>
```

## 7. Rotate `Ed25519` Signing Keys Zero-Downtime

Use `scripts/rotate_signing_key.py` (see [Authentication How-To](../authn/index.md)):

1. Run `--new-kid kid-prod-2 --dry-run` to preview the redacted keyring update, then `--apply` to update `/identity-service/prod/ED25519_SIGNING_KEYS_JSON`.
2. Wait for the `/.well-known/jwks.json` CloudFront cache TTL (`60s`–`300s`) and active JWT lifetimes; downstream `identity-client` verifiers refresh automatically on encountering the new `kid`.
3. Safely prune retired keys with `--prune-kid kid-prod-1 --apply`.

## 8. GitHub Pages Static Documentation

`.github/workflows/deploy-pages.yml` delegates to `srmccray/platform-ci/.github/workflows/reusable-deploy-pages.yml` to build all Diataxis docs and `openapi.json` via `platform-ci build-docs` and publish to GitHub Pages on every push to `main`.

## Specifications & Traceability
- **Governing PRDs**: [PRD-0003](../../project/product/shipped/prd-0003-auth-domain-go-live-and-cicd.md), [PRD-0004](../../project/product/shipped/prd-0004-pre-deploy-guardrails-and-release-reliability.md), [PRD-0005](../../project/product/shipped/prd-0005-container-lambda-integration-kit-and-admin-ops.md), [PRD-0006](../../project/product/shipped/prd-0006-autonomous-delivery-hardening-and-aws-preflight.md), [PRD-0007](../../project/product/shipped/prd-0007-supply-chain-pinning-and-periodic-dependency-review.md), [PRD-0008](../../project/product/shipped/prd-0008-operational-wiring-clean-architecture-and-modularity.md), [PRD-0010](../../project/product/shipped/prd-0010-shared-platform-ci-cutover.md), [PRD-0011](../../project/product/shipped/prd-0011-shared-platform-cdk-cutover.md)
- **Governing ADRs**: [ADR-0015](../../project/adrs/accepted/adr-0015-serverless-lambda-edge-jwks-and-postgres-state.md), [ADR-0017](../../project/adrs/accepted/adr-0017-pre-deploy-parity-container-smoke-and-branch-protection.md), [ADR-0018](../../project/adrs/accepted/adr-0018-lambda-container-images-ecr-and-zero-downtime-cutover.md), [ADR-0019](../../project/adrs/accepted/adr-0019-aws-preflight-path-scoped-deploys-and-autonomous-gates.md), [ADR-0020](../../project/adrs/accepted/adr-0020-immutable-pinning-cooldown-and-human-reviewed-dependency-updates.md), [ADR-0021](../../project/adrs/accepted/adr-0021-dedicated-composition-root-preflight-role-and-verified-schedules.md), [ADR-0023](../../project/adrs/accepted/adr-0023-adopt-sha-pinned-platform-ci-toolkit-and-reusable-workflows.md), [ADR-0024](../../project/adrs/accepted/adr-0024-adopt-sha-pinned-platform-cdk-constructs.md)
- **User Stories**: [US-0011](../../project/user_stories/accepted/us-0011-custom-domain-tls-and-automated-cicd-go-live.md), [US-0012](../../project/user_stories/accepted/us-0012-pre-deploy-container-cdk-synth-and-postgres-ci-gates.md), [US-0013](../../project/user_stories/accepted/us-0013-local-preflight-hooks-and-post-deploy-rollback-safety.md), [US-0014](../../project/user_stories/accepted/us-0014-specops-portfolio-hygiene-and-access-policy-traceability.md), [US-0015](../../project/user_stories/accepted/us-0015-lambda-container-images-node24-ci-and-live-docs.md), [US-0018](../../project/user_stories/accepted/us-0018-aws-preflight-path-scoped-deploys-and-db-smoke-checks.md), [US-0019](../../project/user_stories/accepted/us-0019-static-typing-mutation-enforcement-and-supply-chain-gates.md), [US-0020](../../project/user_stories/accepted/us-0020-proactive-refactoring-synthetic-canary-and-small-pr-governance.md), [US-0021](../../project/user_stories/accepted/us-0021-locked-python-and-node-dependencies-with-zero-floating-installs.md), [US-0022](../../project/user_stories/accepted/us-0022-immutable-github-actions-shas-and-docker-digest-pinning.md), [US-0023](../../project/user_stories/accepted/us-0023-periodic-human-reviewed-dependency-audit-and-cooldown-governance.md), [US-0024](../../project/user_stories/accepted/us-0024-verified-scheduled-workflows-and-readonly-aws-preflight-role.md), [US-0025](../../project/user_stories/accepted/us-0025-acyclic-ddd-composition-root-and-zero-danger-zone-modularity.md), [US-0032](../../project/user_stories/accepted/us-0032-migrate-ci-guardrails-and-hooks-to-platform-ci.md), [US-0033](../../project/user_stories/accepted/us-0033-migrate-deploy-canary-pages-mutation-and-audit-workflows-to-platform-ci.md), [US-0034](../../project/user_stories/accepted/us-0034-cut-infra-over-to-sha-pinned-platform-cdk-with-zero-replacements.md)

---
title: "AWS CDK Serverless Infrastructure Technical Reference"
bounded_context: "infra"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0008, PRD-0010, PRD-0011"
governing_story: "US-0011, US-0012, US-0013, US-0014, US-0018, US-0019, US-0020, US-0021, US-0022, US-0023, US-0024, US-0025, US-0032, US-0033, US-0034"
---

# AWS CDK Serverless Infrastructure Technical Reference

Authoritative technical reference for the **AWS CDK Serverless Infrastructure** bounded context (`infra`), CI/CD workflows, verification scripts, and managed git hooks.

## CDK Modules (`infra/lib/`)

The stack is composed from [`@srmccray/platform-cdk`](https://github.com/srmccray/platform-cdk) factories, pinned in `infra/package.json` as `git+https://github.com/srmccray/platform-cdk.git#<40-char-sha>` (`ignore-scripts=true`). The library's consumer-parity tests reproduce this stack's synthesized template resource for resource.

| Module | Responsibility |
|---|---|
| `infra/lib/identity-service-stack.ts` | Service composition and constants. Each factory is called with identity's overrides:<br>• `createSiteBucket` (`PortalBucket`, TLS-only `enforceSSL: true` default)<br>• `createApiRepository` (`identity-service-api`, 10-image lifecycle)<br>• `createContainerFunction`: ARM64 Docker image asset `identity-service-api-img[-stage]`, 512 MB, X-Ray, `live` alias, one-month log retention, SSM and SES grants<br>• `createEdgeRouting`: `$default` integration, the `execute-api` origin, `AUTH_ROUTE_THROTTLES`, the `/.well-known/*` `JwksEdgeCachePolicy`, the `PortalOAC`, `Distribution` and `LambdaIntegration` ids, and the custom domain/ACM/Route 53 aliases<br>• `createGitHubDeployRole` / `createGitHubPreflightRole` (`legacyWildcardScopes`, so both `repo:<owner>/<repo>:*` and `@id` `sub` patterns work)<br>• `ApiMonitoring` (`Monitoring`, `identity-service-alarms`, TLS-only `enforceSSL: true` default)<br>• `emitStandardOutputs`, with legacy keys `PortalBucketName`, `CustomDomainUrl`, `HttpApiUrl` and the extras `DistributionDomainName`, `LambdaAliasName`, `DeployRoleArn`, `PreflightRoleArn` |
| `infra/bin/infra.ts` | CDK app entrypoint accepting context or env fallbacks (`ACM_CERTIFICATE_ARN`, `HOSTED_ZONE_ID`, `SES_SOURCE_EMAIL`, `ALERT_EMAIL`). |

To upgrade platform-cdk, take a SHA from its `docs/reference/releases.md`, run `npm --prefix infra pkg set "dependencies.@srmccray/platform-cdk=git+https://github.com/srmccray/platform-cdk.git#<sha>"` and `npm --prefix infra install --ignore-scripts`, and attach a `cdk diff` showing 0 replacements to the PR. Do not use `npm install <git-url>`: it writes `github:` shorthand, which `platform-ci supply-chain` rejects.

## Verification & Operations Scripts (`scripts/`)

| Script | Key Flags | Purpose |
|---|---|---|
| `platform-ci lambda-smoke` | `--handler-module`, `--default-test-env`, `--check-oidc` | Smoke-invokes `lambda_handler.handler` inside the ARM64 container (`/healthz`, `/.well-known/openid-configuration`). |
| `platform-ci smoke-check` | `--base-url`, `--retries`, `--retry-delay`, `--timeout`, `--check-db`, `--check-oidc`, `--json` | Deep post-deploy and canary HTTP checks for `/healthz?check_db=true`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/`. |
| `platform-ci aws-preflight` | `--role-arn`, `--diff-file`, `--json` | Simulates required AWS deploy IAM actions and parses `cdk diff` output to flag destructive CloudFormation replacements before merge. |
| `platform-ci mutation-gate` | `--min-score`, `--require-mutants`, `--json` | Parses `mutmut 3` results (`--all true`) and fails when core domain mutation kill score drops below threshold (default `80%`) or zero scored mutants are reported. |
| `platform-ci branch-protection` | `--repo`, `--branch`, `--check`, `--apply`, `--json`, `--required-check` | Inspects or applies required GitHub status checks on `main`. |
| `platform-ci hooks` | `install`, `--check`, `--repo` | Installs and verifies shared `pre-commit` and `pre-push` git hooks. |
| `platform-ci invariants` | `--all`, `--files`, `--ids`, `--registries`, `--links` | Shared SpecOps checker for `<500` line limit, unique frontmatter IDs, complete `REGISTRY.md` files, and resolving relative links. |
| `platform-ci supply-chain` | Configured via `[tool.platform_ci.supply_chain]` | Verifies 40-char Action SHAs, exact `setup-uv` version, `@sha256:` Docker digests across `Dockerfile`, workflows, and `compose*.yml`, `--require-hashes`, exact `infra/package.json` pins + `package-lock.json` + `.npmrc`, zero unpinned `uvx`, and zero external CDN tags in `portal/`. |
| `scripts/dev.py` | `up`, `doctor`, `reset`, `seed`, `token`, `mail`, `webhooks tail` | Local PostgreSQL 16 (default) / SQLite developer sandbox CLI (`compose.dev.yml`, `config/dev-seed.json`). |
| `platform-ci dependency-audit` | `--cooldown-days`, `--allow-emergency-cve`, `--run-audits`, `--json` | Computes `>= 7 day` release-age cooldown cutoff and prints manual human-reviewed refresh commands for Python, Node/CDK, Actions, and Docker. |
| `scripts/bootstrap_ssm.py` | `--dry-run`, `--apply` | Generates and validates `/identity-service/prod/*` SSM SecureString payloads with secret redaction by default. |
| `platform-ci build-docs` | `--docs-dir`, `--out`, `--base-url`, `--openapi-file` | Self-contained Diataxis static HTML docs + `openapi.json` builder for GitHub Pages. |
| `scripts/seed_clients.py` | `--config`, `--base-url`, `--admin-key`, `--dry-run`, `--apply` | Declarative, idempotent OIDC client seeder (`config/clients.movie-ranking.json`). |
| `scripts/rotate_signing_key.py` | `--file`/`--ssm-param`, `--new-kid`/`--prune-kid`, `--dry-run`/`--apply` | Zero-downtime overlapping `Ed25519` key rotation and safe retired-key pruning CLI. |
| `scripts/export_openapi.py` | `--out` | Deterministic offline FastAPI OpenAPI JSON exporter. |

## CI/CD Workflows (`.github/workflows/`)

All workflows pin every `uses:` reference to a 40-char commit SHA (with trailing version comments matching Node 24-compatible tags), pin `astral-sh/setup-uv` to `version: "0.9.26"`, and pin all Docker images to `@sha256:` digests (`ADR-0020`).

| Workflow | Trigger | Guardrails |
|---|---|---|
| `ci.yml` | `push`/`pull_request` on `main`, `workflow_dispatch` | Required branch-protection checks (`SpecOps Invariant & Health Check`, `Test & SpecOps Gate`, `PostgreSQL Alembic Migration Gate`): lockfile check, `platform-ci` invariants/supply-chain/specops-guard, `spec-ops health --architecture`, `ruff`, `mypy`, `pip-audit`, `pytest`, Playwright E2E, portal/CDK tests, ARM64 `verify-lambda-container` + Trivy scan, and Postgres 16 Alembic round-trip. |
| `deploy.yml` | `push`/`pull_request` on `main`, `workflow_dispatch` | Thin caller to `srmccray/platform-ci/.github/workflows/reusable-deploy-serverless.yml`: PR `cdk diff` + `aws-preflight`, path-scoped CDK deploy, Alembic upgrade, S3/CloudFront sync, ECR push, Lambda `live` alias promotion, and `/healthz?check_db=true` + OIDC smoke check with automatic rollback. |
| `deploy-pages.yml` | `push` on `main` (`docs/**`, `src/**`, `scripts/export_openapi.py`, workflow), `workflow_dispatch` | Thin caller to `reusable-deploy-pages.yml`: exports `openapi.json` and builds Diataxis docs via `platform-ci build-docs` for GitHub Pages. |
| `mutation.yml` | Weekly `schedule` + `workflow_dispatch` | Thin caller to `reusable-mutation.yml`: runs `mutmut` and enforces `>=80%` kill score via `platform-ci mutation-gate`. |
| `canary.yml` | Every 6 hours (`17 */6 * * *`) + `workflow_dispatch` | Thin caller to `reusable-canary.yml`: runs `platform-ci smoke-check --base-url "https://auth.stephenmccray.com" --check-db --check-oidc`. |
| `dependency-audit.yml` | Monthly (`0 8 1 * *`) + `workflow_dispatch` | Thin caller to `reusable-dependency-audit.yml`: read-only `platform-ci dependency-audit --cooldown-days 7`, `pip-audit`, and `npm audit --audit-level=high`. |

Automated version-bump PRs are disabled in `.github/dependabot.yml` (`open-pull-requests-limit: 0` across `github-actions`, `uv`, `npm` `/infra`, and `docker`); passive GitHub Security Alerts remain enabled. See [Periodic Dependency Review Runbook](../../how-to/infra/dependency-review.md).

## Acyclic Composition Root (`src/composition/`)

FastAPI assembly (`src/composition/app.py`), Milestone 2 router wiring (`src/composition/milestone2_wiring.py`), and deterministic OpenAPI export (`src/composition/openapi_export.py`) are isolated in `src/composition/` so bounded contexts import shared-kernel primitives from `src/core/` with **zero cyclic dependencies** (`uv run spec-ops health --architecture`, **ADR-0021**). Entrypoints (`lambda_handler.py`, `scripts/export_openapi.py`) import from `composition.*`.

## Access Policy Controls Reference

Runtime settings governing portal sign-in restrictions (traced via [US-0014](../../project/user_stories/accepted/us-0014-specops-portfolio-hygiene-and-access-policy-traceability.md) and `tests/access_policy.feature`):
- `ALLOW_PASSWORD_AUTH` (default `true`): When `false`, password registration, login, set-password, and reset endpoints return HTTP `403` and `GET /v1/auth/config` reports `password_auth_enabled: false`.
- `ALLOWED_EMAILS` (optional comma-separated list): Case-insensitive allowlist enforced during Google OAuth sign-in before user provisioning or session issuance.

## Specifications & Traceability
- **Governing ADRs**: [ADR-0015](../../project/adrs/accepted/adr-0015-serverless-lambda-edge-jwks-and-postgres-state.md), [ADR-0017](../../project/adrs/accepted/adr-0017-pre-deploy-parity-container-smoke-and-branch-protection.md), [ADR-0018](../../project/adrs/accepted/adr-0018-lambda-container-images-ecr-and-zero-downtime-cutover.md), [ADR-0019](../../project/adrs/accepted/adr-0019-aws-preflight-path-scoped-deploys-and-autonomous-gates.md), [ADR-0020](../../project/adrs/accepted/adr-0020-immutable-pinning-cooldown-and-human-reviewed-dependency-updates.md), [ADR-0021](../../project/adrs/accepted/adr-0021-dedicated-composition-root-preflight-role-and-verified-schedules.md), [ADR-0023](../../project/adrs/accepted/adr-0023-adopt-sha-pinned-platform-ci-toolkit-and-reusable-workflows.md), [ADR-0024](../../project/adrs/accepted/adr-0024-adopt-sha-pinned-platform-cdk-constructs.md)
- **Governing PRDs**: [PRD-0003](../../project/product/shipped/prd-0003-auth-domain-go-live-and-cicd.md), [PRD-0004](../../project/product/shipped/prd-0004-pre-deploy-guardrails-and-release-reliability.md), [PRD-0005](../../project/product/shipped/prd-0005-container-lambda-integration-kit-and-admin-ops.md), [PRD-0006](../../project/product/shipped/prd-0006-autonomous-delivery-hardening-and-aws-preflight.md), [PRD-0007](../../project/product/shipped/prd-0007-supply-chain-pinning-and-periodic-dependency-review.md), [PRD-0008](../../project/product/shipped/prd-0008-operational-wiring-clean-architecture-and-modularity.md), [PRD-0010](../../project/product/shipped/prd-0010-shared-platform-ci-cutover.md), [PRD-0011](../../project/product/shipped/prd-0011-shared-platform-cdk-cutover.md)
- **User Stories**: [US-0011](../../project/user_stories/accepted/us-0011-custom-domain-tls-and-automated-cicd-go-live.md), [US-0012](../../project/user_stories/accepted/us-0012-pre-deploy-container-cdk-synth-and-postgres-ci-gates.md), [US-0013](../../project/user_stories/accepted/us-0013-local-preflight-hooks-and-post-deploy-rollback-safety.md), [US-0014](../../project/user_stories/accepted/us-0014-specops-portfolio-hygiene-and-access-policy-traceability.md), [US-0018](../../project/user_stories/accepted/us-0018-aws-preflight-path-scoped-deploys-and-db-smoke-checks.md), [US-0019](../../project/user_stories/accepted/us-0019-static-typing-mutation-enforcement-and-supply-chain-gates.md), [US-0020](../../project/user_stories/accepted/us-0020-proactive-refactoring-synthetic-canary-and-small-pr-governance.md), [US-0021](../../project/user_stories/accepted/us-0021-locked-python-and-node-dependencies-with-zero-floating-installs.md), [US-0022](../../project/user_stories/accepted/us-0022-immutable-github-actions-shas-and-docker-digest-pinning.md), [US-0023](../../project/user_stories/accepted/us-0023-periodic-human-reviewed-dependency-audit-and-cooldown-governance.md), [US-0024](../../project/user_stories/accepted/us-0024-verified-scheduled-workflows-and-readonly-aws-preflight-role.md), [US-0025](../../project/user_stories/accepted/us-0025-acyclic-ddd-composition-root-and-zero-danger-zone-modularity.md), [US-0032](../../project/user_stories/accepted/us-0032-migrate-ci-guardrails-and-hooks-to-platform-ci.md), [US-0033](../../project/user_stories/accepted/us-0033-migrate-deploy-canary-pages-mutation-and-audit-workflows-to-platform-ci.md), [US-0034](../../project/user_stories/accepted/us-0034-cut-infra-over-to-sha-pinned-platform-cdk-with-zero-replacements.md)
- **Interactive Visualizer**: [Explore `infra` in 2D Visualizer](../../visualizer/?focus=infra#tab=canvas&focus=infra)

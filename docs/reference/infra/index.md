---
title: "AWS CDK Serverless Infrastructure Technical Reference"
bounded_context: "infra"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0004"
governing_story: "US-0011, US-0012, US-0013, US-0014"
---

# AWS CDK Serverless Infrastructure Technical Reference

Authoritative technical reference for the **AWS CDK Serverless Infrastructure** bounded context (`infra`), CI/CD workflows, verification scripts, and managed git hooks.

## CDK Modules (`infra/lib/`)

| Module | Responsibility |
|---|---|
| `infra/lib/identity-service-stack.ts` | S3 OAC Portal bucket, ECR repository (`identity-service-api`, 10-image lifecycle), ARM64 `DockerImageFunction` (`identity-service-api-img`, `512 MB`, X-Ray) + `live` alias, API Gateway HTTP API with per-route PascalCase throttles, CloudFront distribution, and outputs (`EcrRepositoryUri`, `LambdaFunctionName`). |
| `infra/lib/domain.ts` | Custom domain routing (`certificateArn` import or `hostedZoneId` DNS-validated ACM cert) and optional Route 53 A/AAAA Alias records. |
| `infra/lib/deploy-role.ts` | Least-privilege GitHub Actions OIDC deploy role supporting both `repo:<owner>/<repo>:*` and numeric `@id` suffix `sub` patterns, plus ECR push/pull, Lambda alias, SSM, S3, CloudFront, and CDK bootstrap grants. |
| `infra/lib/monitoring.ts` | CloudWatch alarms (`identity-service-alarms`) for API 5XX errors and Lambda errors. |

## Verification & Operations Scripts (`scripts/`)

| Script | Key Flags | Purpose |
|---|---|---|
| `scripts/package_lambda.sh` | `--check`, `--filter-requirements`, `--requirements`, `--package-dir`, `--out`, `--max-zip-mb` | Offline ARM64 workspace Lambda bundler stripping runtime/CLI bloat and enforcing zip size budget. |
| `scripts/lambda_smoke.py` | `--zip`, `--max-zip-mb`, `--skip-handler` | Verifies compressed archive size budget and smoke-invokes `lambda_handler.handler` (`/healthz`, `/.well-known/openid-configuration`). |
| `scripts/smoke_check.py` | `--base-url`, `--retries`, `--retry-delay`, `--timeout`, `--json` | Deep post-deploy HTTP checks for `/healthz`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/`. |
| `scripts/verify_branch_protection.py` | `--repo`, `--branch`, `--check`, `--apply`, `--json`, `--required-check` | Inspects or applies required GitHub status checks on `main`. |
| `scripts/install_hooks.sh` | `--repo`, `--check` | Installs and verifies version-controlled `scripts/hooks/pre-commit` and `scripts/hooks/pre-push`. |
| `scripts/ci_invariants.py` | `--file-limits`, `--numbering`, `--registries`, `--links`, `--max-lines` | Standalone CI checker for `<500` line limit, unique frontmatter IDs, complete `REGISTRY.md` files, and resolving relative links in `docs/project/`. |
| `scripts/bootstrap_ssm.py` | `--dry-run`, `--apply` | Generates and validates `/identity-service/prod/*` SSM SecureString payloads with secret redaction by default. |
| `scripts/build_docs.py` | `--docs-dir`, `--out`, `--base-url`, `--skip-openapi` | Self-contained Diataxis static HTML docs + `openapi.json` builder for GitHub Pages. |
| `scripts/seed_clients.py` | `--config`, `--base-url`, `--admin-key`, `--dry-run`, `--apply` | Declarative, idempotent OIDC client seeder (`config/clients.movie-ranking.json`). |
| `scripts/rotate_signing_key.py` | `--file`/`--ssm-param`, `--new-kid`/`--prune-kid`, `--dry-run`/`--apply` | Zero-downtime overlapping `Ed25519` key rotation and safe retired-key pruning CLI. |
| `scripts/export_openapi.py` | `--out` | Deterministic offline FastAPI OpenAPI JSON exporter. |

## CI/CD Workflows (`.github/workflows/`)

All workflows use Node 24-compatible action versions (`checkout@v7`, `setup-python@v7`, `setup-node@v7`, `setup-uv@v10.4.2`, `configure-aws-credentials@v6`, `setup-qemu-action@v4`, `paths-filter@v4`, `configure-pages@v6`, `upload-pages-artifact@v5`, `deploy-pages@v5`).

| Workflow | Trigger | Guardrails |
|---|---|---|
| `ci.yml` | `push`/`pull_request` on `main` | Path-filtered (`docs/project/**`, `infra/**`, `portal/**`, `alembic/**`, `examples/**`, `.github/workflows/**`): lockfile check, `ci_invariants.py`, `spec-ops health`, `uvx ruff check`, `pytest --ignore=tests/e2e`, Playwright Chromium E2E, all `portal/tests/*.test.mjs` + CDK assertions. |
| `deploy.yml` | `push`/`pull_request` on `main`, `workflow_dispatch` | Serialized `concurrency` (`cancel-in-progress: false`), `BUILDX_NO_DEFAULT_ATTESTATIONS=1`; `test-and-verify` (ARM64 `Dockerfile` build + `lambda_smoke.py` + CDK synth/assertions + all portal tests); `postgres-migrations` (Postgres 16 Alembic round-trip); `deploy` (CDK, Alembic, S3, ECR push, Lambda `live` alias promotion, CloudFront invalidation, deep smoke check with automatic rollback). |
| `deploy-pages.yml` | `push` on `main`, `workflow_dispatch` | Unconditionally builds Diataxis docs and `openapi.json` via `scripts/build_docs.py` and deploys to GitHub Pages. |

## Access Policy Controls Reference

Runtime settings governing portal sign-in restrictions (traced via [US-0014](../../project/user_stories/accepted/us-0014-specops-portfolio-hygiene-and-access-policy-traceability.md) and `tests/access_policy.feature`):
- `ALLOW_PASSWORD_AUTH` (default `true`): When `false`, password registration, login, set-password, and reset endpoints return HTTP `403` and `GET /v1/auth/config` reports `password_auth_enabled: false`.
- `ALLOWED_EMAILS` (optional comma-separated list): Case-insensitive allowlist enforced during Google OAuth sign-in before user provisioning or session issuance.

## Specifications & Traceability
- **Governing ADRs**: [ADR-0015](../../project/adrs/accepted/adr-0015-serverless-lambda-edge-jwks-and-postgres-state.md), [ADR-0017](../../project/adrs/accepted/adr-0017-pre-deploy-parity-container-smoke-and-branch-protection.md)
- **Governing PRDs**: [PRD-0003](../../project/product/shipped/prd-0003-auth-domain-go-live-and-cicd.md), [PRD-0004](../../project/product/shipped/prd-0004-pre-deploy-guardrails-and-release-reliability.md)
- **User Stories**: [US-0011](../../project/user_stories/accepted/us-0011-custom-domain-tls-and-automated-cicd-go-live.md), [US-0012](../../project/user_stories/accepted/us-0012-pre-deploy-container-cdk-synth-and-postgres-ci-gates.md), [US-0013](../../project/user_stories/accepted/us-0013-local-preflight-hooks-and-post-deploy-rollback-safety.md), [US-0014](../../project/user_stories/accepted/us-0014-specops-portfolio-hygiene-and-access-policy-traceability.md)
- **Interactive Visualizer**: [Explore `infra` in 2D Visualizer](../../visualizer/?focus=infra#tab=canvas&focus=infra)

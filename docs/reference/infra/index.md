---
title: "AWS CDK Serverless Infrastructure Technical Reference"
bounded_context: "infra"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0006"
governing_story: "US-0011, US-0012, US-0013, US-0014, US-0018, US-0019, US-0020"
---

# AWS CDK Serverless Infrastructure Technical Reference

Authoritative technical reference for the **AWS CDK Serverless Infrastructure** bounded context (`infra`), CI/CD workflows, verification scripts, and managed git hooks.

## CDK Modules (`infra/lib/`)

| Module | Responsibility |
|---|---|
| `infra/lib/identity-service-stack.ts` | S3 OAC Portal bucket, ECR repository (`identity-service-api`, 10-image lifecycle), ARM64 `DockerImageFunction` (`identity-service-api-img`, `512 MB`, X-Ray) + `live` alias, multi-stage `-c stage=staging` suffixing, and stack outputs (`EcrRepositoryUri`, `LambdaFunctionName`). |
| `infra/lib/edge-routing.ts` | API Gateway HTTP API with per-route PascalCase throttles, CloudFront distribution, `SpaRewriteFunction`, `JwksEdgeCachePolicy`, and custom domain attachment attached directly to the owning `Stack` for byte-identical logical IDs. |
| `infra/lib/domain.ts` | Custom domain routing (`certificateArn` import or `hostedZoneId` DNS-validated ACM cert) and optional Route 53 A/AAAA Alias records. |
| `infra/lib/deploy-role.ts` | Least-privilege GitHub Actions OIDC deploy role supporting both `repo:<owner>/<repo>:*` and numeric `@id` suffix `sub` patterns, plus ECR push/pull, Lambda alias, SSM, S3, CloudFront, and CDK bootstrap grants. |
| `infra/lib/monitoring.ts` | CloudWatch alarms (`identity-service-alarms`) for API 5XX errors and Lambda errors. |

## Verification & Operations Scripts (`scripts/`)

| Script | Key Flags | Purpose |
|---|---|---|
| `scripts/package_lambda.sh` | `--check`, `--filter-requirements`, `--requirements`, `--package-dir`, `--out`, `--max-zip-mb` | Offline ARM64 workspace Lambda bundler stripping runtime/CLI bloat and enforcing zip size budget. |
| `scripts/lambda_smoke.py` | `--zip`, `--max-zip-mb`, `--skip-handler` | Verifies compressed archive size budget and smoke-invokes `lambda_handler.handler` (`/healthz`, `/.well-known/openid-configuration`). |
| `scripts/smoke_check.py` | `--base-url`, `--retries`, `--retry-delay`, `--timeout`, `--no-check-db`, `--json` | Deep post-deploy and canary HTTP checks for `/healthz?check_db=true` (opt out via `--no-check-db`), `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/`. |
| `scripts/simulate_deploy_iam.py` | `--role-arn`, `--diff-file`, `--json` | Simulates required AWS deploy IAM actions and parses `cdk diff` output to flag destructive CloudFormation replacements before merge. |
| `scripts/check_mutation_score.py` | `--min-score`, `--json` | Parses `mutmut` results and fails when core domain mutation kill score drops below threshold (default `80%`). |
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
| `ci.yml` | `push`/`pull_request` on `main` | Path-filtered (`docs/project/**`, `infra/**`, `portal/**`, `alembic/**`, `examples/**`, `.github/workflows/**`): lockfile check, `ci_invariants.py`, `spec-ops health`, `uvx ruff check`, strict `mypy`, `pip-audit` (`--no-deps --disable-pip`), `pytest --ignore=tests/e2e`, Playwright Chromium E2E, all `portal/tests/*.test.mjs` + CDK/`cdk-nag` assertions. |
| `deploy.yml` | `push`/`pull_request` on `main`, `workflow_dispatch` | Serialized `concurrency` (`cancel-in-progress: false`), `BUILDX_NO_DEFAULT_ATTESTATIONS=1`, `dorny/paths-filter@v4` scoping (`infra`, `alembic`, `portal`, `runtime`; docs-only merges skip AWS rollout); `test-and-verify` (ARM64 `Dockerfile` build + `lambda_smoke.py` + Trivy `CRITICAL` CVE scan + CDK synth/assertions + portal tests); `aws-preflight` (optional PR `cdk diff` + `simulate_deploy_iam.py` when `AWS_PREFLIGHT_ROLE_ARN` is set); `postgres-migrations` (Postgres 16 Alembic round-trip); `deploy` (conditional CDK, Alembic, S3, ECR push, Lambda `live` alias promotion, CloudFront invalidation, `/healthz?check_db=true` smoke check with automatic rollback). |
| `deploy-pages.yml` | `push` on `main` (`docs/**`, `src/**`, `scripts/build_docs.py`, workflow), `workflow_dispatch` | Builds Diataxis docs and `openapi.json` via `scripts/build_docs.py` and deploys to GitHub Pages. |
| `mutation.yml` | Weekly `schedule` + `workflow_dispatch` | Runs `mutmut` on core domain modules and enforces `>=80%` kill score via `scripts/check_mutation_score.py`. |
| `canary.yml` | Every 6 hours (`0 */6 * * *`) + `workflow_dispatch` | Runs `scripts/smoke_check.py --base-url "https://auth.stephenmccray.com" --retries 3 --retry-delay 5 --timeout 20`. |

Automated dependency updates are configured in `.github/dependabot.yml` for `github-actions`, `uv`, `npm` (`/infra`), and `docker`.

## Access Policy Controls Reference

Runtime settings governing portal sign-in restrictions (traced via [US-0014](../../project/user_stories/accepted/us-0014-specops-portfolio-hygiene-and-access-policy-traceability.md) and `tests/access_policy.feature`):
- `ALLOW_PASSWORD_AUTH` (default `true`): When `false`, password registration, login, set-password, and reset endpoints return HTTP `403` and `GET /v1/auth/config` reports `password_auth_enabled: false`.
- `ALLOWED_EMAILS` (optional comma-separated list): Case-insensitive allowlist enforced during Google OAuth sign-in before user provisioning or session issuance.

## Specifications & Traceability
- **Governing ADRs**: [ADR-0015](../../project/adrs/accepted/adr-0015-serverless-lambda-edge-jwks-and-postgres-state.md), [ADR-0017](../../project/adrs/accepted/adr-0017-pre-deploy-parity-container-smoke-and-branch-protection.md), [ADR-0018](../../project/adrs/accepted/adr-0018-lambda-container-images-ecr-and-zero-downtime-cutover.md), [ADR-0019](../../project/adrs/accepted/adr-0019-aws-preflight-path-scoped-deploys-and-autonomous-gates.md)
- **Governing PRDs**: [PRD-0003](../../project/product/shipped/prd-0003-auth-domain-go-live-and-cicd.md), [PRD-0004](../../project/product/shipped/prd-0004-pre-deploy-guardrails-and-release-reliability.md), [PRD-0005](../../project/product/shipped/prd-0005-container-lambda-integration-kit-and-admin-ops.md), [PRD-0006](../../project/product/accepted/prd-0006-autonomous-delivery-hardening-and-aws-preflight.md)
- **User Stories**: [US-0011](../../project/user_stories/accepted/us-0011-custom-domain-tls-and-automated-cicd-go-live.md), [US-0012](../../project/user_stories/accepted/us-0012-pre-deploy-container-cdk-synth-and-postgres-ci-gates.md), [US-0013](../../project/user_stories/accepted/us-0013-local-preflight-hooks-and-post-deploy-rollback-safety.md), [US-0014](../../project/user_stories/accepted/us-0014-specops-portfolio-hygiene-and-access-policy-traceability.md), [US-0018](../../project/user_stories/accepted/us-0018-aws-preflight-path-scoped-deploys-and-db-smoke-checks.md), [US-0019](../../project/user_stories/accepted/us-0019-static-typing-mutation-enforcement-and-supply-chain-gates.md), [US-0020](../../project/user_stories/accepted/us-0020-proactive-refactoring-synthetic-canary-and-small-pr-governance.md)
- **Interactive Visualizer**: [Explore `infra` in 2D Visualizer](../../visualizer/?focus=infra#tab=canvas&focus=infra)

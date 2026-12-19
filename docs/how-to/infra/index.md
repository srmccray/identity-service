---
title: "AWS CDK Serverless Infrastructure & Production Go-Live Runbook"
bounded_context: "infra"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0005"
governing_story: "US-0011, US-0012, US-0013, US-0014, US-0015"
---

# AWS CDK Serverless Infrastructure & Go-Live Runbook (`auth.stephenmccray.com`)

Deploy `https://auth.stephenmccray.com` on AWS CloudFront, S3 (OAC), HTTP API Gateway, and ARM64 Python 3.13 Lambda Container Images (`FastAPI + Mangum`, ECR) with PostgreSQL, AWS SES, pre-deploy CI/CD guardrails, and automatic `live` alias rollback.

## 1. Managed PostgreSQL & AWS Account Prerequisites

1. **Provision PostgreSQL** (e.g., Neon serverless Postgres or AWS RDS) and capture the asyncpg connection string (`postgresql+asyncpg://...`). Lambda uses `USE_NULL_POOL=true` cleanly with pooled serverless Postgres.
2. **Verify AWS Region (`us-east-1`) Prerequisites:**
   - Bootstrap CDK once: `cd infra && npm install --no-package-lock && npx cdk bootstrap`
   - Ensure GitHub Actions OIDC provider `token.actions.githubusercontent.com` exists in IAM.
   - Verify sender domain `stephenmccray.com` (e.g., `noreply@stephenmccray.com`) in AWS SES.

## 2. Install Local Git Hooks & Preflight Parity

Install the version-controlled `pre-commit` and `pre-push` hooks so local checks mirror CI before pushing:

```bash
bash scripts/install_hooks.sh
bash scripts/install_hooks.sh --check
```

- **`pre-commit`** enforces backlog isolation (ADR-0005), `uv lock --check` (ADR-0011), `bash -n` (plus `shellcheck` if installed) on staged shell scripts, `uvx ruff check` on staged Python files, anti-mock test audit (ADR-0003), secret scanning (ADR-0012), and `uv run spec-ops health` (ADR-0002).
- **`pre-push`** runs `uv lock --check`, `uv run spec-ops health`, `scripts/ci_invariants.py --file-limits --numbering --registries --links`, `bash -n` on scripts, `uv run pytest`, Node portal/infra tests, and conditional `infra` `tsc --noEmit` + `cdk-template.test.ts` + `cdk synth --quiet` when `infra/` changes (or `FORCE_INFRA_CHECKS=1`).

## 3. Choose Custom Domain & ACM TLS Strategy (`infra/lib/domain.ts`)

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
npm install --no-package-lock
npm test               # Node source tests + tsc --noEmit + Template.fromStack assertions
npx cdk synth --quiet  # Writes template to infra/.cdk.out/
npx cdk deploy -c hostedZoneId=Z... -c sesSourceEmail=noreply@stephenmccray.com
```

Verify or enforce required status checks on `main` (requires GitHub admin permissions for `--apply`):

```bash
uv run python scripts/verify_branch_protection.py --check
# To configure required checks:
uv run python scripts/verify_branch_protection.py --apply
```

Required checks:
- `SpecOps Invariant & Health Check` (`ci.yml`: file limits, numbering, registry completeness, relative links, `ruff`, `pytest`, Node/CDK checks on `infra/**`/`portal/**` changes)
- `Test & SpecOps Gate` (`deploy.yml`: lockfile check, `pytest --ignore=tests/e2e`, all `portal/tests/*.test.mjs` + infra Node tests, `tsc --noEmit`, `cdk-template.test.ts`, offline `cdk synth`, OpenAPI export, ARM64 `Dockerfile` build with `--provenance=false` + `lambda_smoke.py`)
- `PostgreSQL Alembic Migration Gate` (`deploy.yml`: Postgres 16 `alembic upgrade head` -> `downgrade base` -> `upgrade head` + revision invariants)

## 6. Post-Deploy Smoke Checks, Container Cutover & Lambda `live` Alias Rollback

Milestone 3 migrates Lambda from zip packaging to ARM64 container images (`Dockerfile`, ECR repository `identity-service-api` retaining the latest 10 images) under **ADR-0018**. Because AWS cannot change `PackageType` in-place from `Zip` to `Image`, CDK deploys the container function as `identity-service-api-img` and switches API Gateway cleanly with zero downtime. `deploy.yml` sets `BUILDX_NO_DEFAULT_ATTESTATIONS=1` and `--provenance=false` so pushed images remain Lambda-compatible.

Every deployment on `main` runs under a non-cancelling `concurrency` group (`deploy-identity-service`). It resolves `PortalBucketName`, `LambdaFunctionName`, `DistributionId`, and `EcrRepositoryUri` from stack outputs, pushes the image to ECR, records the current `live` alias version, publishes a new Lambda version, shifts `live`, invalidates CloudFront, and runs:

```bash
uv run python scripts/smoke_check.py --base-url "https://auth.stephenmccray.com"
```

This verifies `/healthz`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/` HTML. If any check fails, the workflow automatically restores the `live` alias to the previous version and exits non-zero.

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

`.github/workflows/deploy-pages.yml` builds all Diataxis docs and `openapi.json` via `scripts/build_docs.py` (no external `spec-ops` binary required on runners) and publishes to GitHub Pages on every push to `main`.

## Specifications & Traceability
- **Governing PRDs**: [PRD-0003](../../project/product/shipped/prd-0003-auth-domain-go-live-and-cicd.md), [PRD-0004](../../project/product/shipped/prd-0004-pre-deploy-guardrails-and-release-reliability.md), [PRD-0005](../../project/product/accepted/prd-0005-container-lambda-integration-kit-and-admin-ops.md)
- **Governing ADRs**: [ADR-0015](../../project/adrs/accepted/adr-0015-serverless-lambda-edge-jwks-and-postgres-state.md), [ADR-0017](../../project/adrs/accepted/adr-0017-pre-deploy-parity-container-smoke-and-branch-protection.md), [ADR-0018](../../project/adrs/accepted/adr-0018-lambda-container-images-ecr-and-zero-downtime-cutover.md)
- **User Stories**: [US-0011](../../project/user_stories/accepted/us-0011-custom-domain-tls-and-automated-cicd-go-live.md), [US-0012](../../project/user_stories/accepted/us-0012-pre-deploy-container-cdk-synth-and-postgres-ci-gates.md), [US-0013](../../project/user_stories/accepted/us-0013-local-preflight-hooks-and-post-deploy-rollback-safety.md), [US-0014](../../project/user_stories/accepted/us-0014-specops-portfolio-hygiene-and-access-policy-traceability.md), [US-0015](../../project/user_stories/accepted/us-0015-lambda-container-images-node24-ci-and-live-docs.md)

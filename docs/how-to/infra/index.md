---
title: "AWS CDK Serverless Infrastructure & Production Go-Live Runbook"
bounded_context: "infra"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0003"
governing_story: "US-0011"
---

# AWS CDK Serverless Infrastructure & Go-Live Runbook (`auth.stephenmccray.com`)

Deploy `https://auth.stephenmccray.com` on AWS CloudFront, S3 (OAC), HTTP API Gateway, and ARM64 Python 3.13 Lambda (`FastAPI + Mangum`) with PostgreSQL, AWS SES, and GitHub Actions OIDC CI/CD.

## 1. Managed PostgreSQL & AWS Account Prerequisites

1. **Provision PostgreSQL** (e.g., Neon serverless Postgres or AWS RDS) and capture the asyncpg connection string (`postgresql+asyncpg://...`). Lambda uses `USE_NULL_POOL=true` cleanly with pooled serverless Postgres.
2. **Verify AWS Region (`us-east-1`) Prerequisites:**
   - Bootstrap CDK once: `cd infra && npm install && npx cdk bootstrap`
   - Ensure GitHub Actions OIDC provider `token.actions.githubusercontent.com` exists in IAM.
   - Verify sender domain `stephenmccray.com` (e.g., `noreply@stephenmccray.com`) in AWS SES.

## 2. Choose Custom Domain & ACM TLS Strategy (`infra/lib/domain.ts`)

- **Option A — DNS hosted in AWS Route 53:** Pass your `hostedZoneId` (`-c hostedZoneId=Z...` or `HOSTED_ZONE_ID` GitHub repo variable). CDK provisions a DNS-validated ACM certificate in `us-east-1`, attaches `auth.stephenmccray.com` to CloudFront, and creates `A` + `AAAA` Alias records automatically.
- **Option B — External DNS (Cloudflare / registrar):** Request an ACM certificate in `us-east-1` for `auth.stephenmccray.com`, complete DNS CNAME validation, then pass its ARN (`-c certificateArn=arn:aws:acm:...` or `ACM_CERTIFICATE_ARN` variable). Point `auth.stephenmccray.com` CNAME to the `DistributionDomainName` output.

## 3. Bootstrap SSM `SecureString` Secrets

Never embed secrets in Lambda environment variables, CDK templates, or GitHub commits (ADR-0015). Preview safely first, then apply:

```bash
uv run python scripts/bootstrap_ssm.py --dry-run \
  --database-url "postgresql+asyncpg://..." \
  --google-client-id "<google-client-id>" \
  --google-client-secret "<google-client-secret>" \
  --ses-source-email "noreply@stephenmccray.com"

# Repeat with --apply when ready to write /identity-service/prod/* SecureStrings
```

## 4. Google OAuth Console Configuration

In Google Cloud Console for your OAuth Web Client:
- **Authorized JavaScript Origin:** `https://auth.stephenmccray.com`
- **Authorized Redirect URI:** `https://auth.stephenmccray.com/v1/auth/google/callback`

## 5. Initial CDK Deploy & GitHub Actions Secrets / Variables

```bash
cd infra
npm install
npm run test     # Offline Node stack invariants
npx cdk synth    # Writes template to infra/.cdk.out/
npx cdk deploy -c hostedZoneId=Z... -c sesSourceEmail=noreply@stephenmccray.com
```

Configure in GitHub Repository **Settings → Secrets and variables → Actions**:
- **Secrets:** `AWS_DEPLOY_ROLE_ARN` (from `DeployRoleArn` output; optional `S3_BUCKET_NAME`, `LAMBDA_FUNCTION_NAME`, `CLOUDFRONT_DISTRIBUTION_ID`—resolved automatically from CloudFormation if omitted).
- **Variables:** `ENABLE_CDK_DEPLOY=true`, `ENABLE_SMOKE_CHECK=true`, `HOSTED_ZONE_ID` (or `ACM_CERTIFICATE_ARN`), `SES_SOURCE_EMAIL`.

Once `AWS_DEPLOY_ROLE_ARN` is set, every push to `main` validates `uv lock --check`, tests, OpenAPI export, and `scripts/package_lambda.sh --check`, optionally updates CDK infra, runs `alembic upgrade head` against SSM `DATABASE_URL`, syncs `portal/` to S3, builds the ARM64 Lambda zip offline (`--no-deps` for `identity-client`), updates Lambda, invalidates CloudFront, and checks `/healthz` + `/.well-known/jwks.json`.

## 6. Rotate `Ed25519` Signing Keys Zero-Downtime

1. Add a new `Ed25519` PKCS#8 private key to `/identity-service/prod/ED25519_SIGNING_KEYS_JSON` alongside the retiring key and update `active_kid`.
2. Wait for the `/.well-known/jwks.json` CloudFront cache TTL (`60s`–`300s`); downstream `identity-client` verifiers refresh automatically on encountering the new `kid`.

## Specifications & Traceability
- **Governing PRD**: [PRD-0003](../../project/product/accepted/prd-0003-auth-domain-go-live-and-cicd.md)
- **User Story**: [US-0011](../../project/user_stories/accepted/us-0011-custom-domain-tls-and-automated-cicd-go-live.md)

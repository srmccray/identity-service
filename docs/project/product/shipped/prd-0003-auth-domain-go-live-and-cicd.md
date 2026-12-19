---
id: '0003'
title: Production Go-Live on auth.stephenmccray.com & Automated CI/CD Pipeline
status: Shipped
shipped_date: 2026-12-18
created: 2026-12-18
target_persona: Devon, Elena
component: infra
---

# PRD-0003 — Production Go-Live on `auth.stephenmccray.com` & Automated CI/CD Pipeline

## Who this is for

- **Devon (Serverless Platform & Security Operator)**: Needs `auth.stephenmccray.com` provisioned with CloudFront custom domain routing, ACM TLS, optional Route 53 DNS alias records, offline-packaged Lambda workspace dependencies, and automated Alembic database migrations inside GitHub Actions.
- **Elena (Consumer & Multi-App User)**: Needs production password reset emails delivered via AWS SES with a direct clickable `https://auth.stephenmccray.com/reset-password?token=...` link.

## What the person cannot do today

- `create_app()` always defaults to `InMemoryEmailSender()` even when `SES_SOURCE_EMAIL` is configured, and password reset notifications lack a clickable Hosted Portal URL.
- `IdentityServiceStack` accepts `domainName` and `hostedZoneName` props but does not attach `domainNames` or an ACM TLS certificate to CloudFront, grant `ses:SendEmail`, or grant the GitHub OIDC deploy role SSM parameter + CDK deploy permissions.
- `.github/workflows/deploy.yml` calls `pip install /var/task/packages/identity-client /var/task`, which attempts a PyPI lookup for the workspace-local `identity-client` package, and skips Alembic migrations and CDK deployment.
- Operators lack a dry-runnable SSM bootstrap helper to generate and validate `/identity-service/prod/*` parameters safely.

## What good looks like

1. **Production SES Email Wiring & Portal Links (`identity`)**: Selecting `SESEmailSender` automatically when `SES_SOURCE_EMAIL` is set and rendering clickable Hosted Portal reset links (`{issuer}/reset-password?token=...`).
2. **Custom Domain TLS, Route 53 & Least-Privilege IAM (`infra`)**: Optional `certificateArn` and `hostedZoneId` support on `IdentityServiceStack`, Lambda `ses:SendEmail` permissions, and CI deploy role SSM + CDK permissions while preserving lookup-free offline synth and zero hardcoded secrets.
3. **Offline Workspace Packaging & Automated CI/CD (`infra`)**: `scripts/package_lambda.sh` resolving `identity-client` locally without PyPI, plus `.github/workflows/deploy.yml` gating on tests, `uv lock --check`, optional `cdk deploy`, `alembic upgrade head`, S3 portal sync, Lambda rollout, CloudFront invalidation, and live smoke checks.
4. **SSM Bootstrap Helper & Go-Live Runbook (`infra`)**: `scripts/bootstrap_ssm.py --dry-run` / `--apply` and complete step-by-step operator documentation in `docs/how-to/infra/index.md`.

## What this does not do

- Does not provision an AWS RDS/Neon PostgreSQL cluster inside CDK (PostgreSQL remains externally managed via `DATABASE_URL` in SSM).
- Does not modify existing Milestone 1 runtime auth flows, OIDC contracts, or Milestone 2 workspace/RBAC/MFA scope (`PRD-0002`).

## Checkable Outcomes

1. Configuring `SES_SOURCE_EMAIL` in `Settings` causes `create_app()` to instantiate `SESEmailSender` (defaulting to `InMemoryEmailSender` when unset) and formats password reset emails with a clickable `{issuer}/reset-password?token=...` link.
2. Configuring `IdentityServiceStack` with `hostedZoneId` and/or `certificateArn` attaches `auth.stephenmccray.com` and an ACM TLS certificate to CloudFront (with optional Route 53 A/AAAA Alias records), grants Lambda `ses:SendEmail` permissions, and grants the GitHub OIDC deploy role SSM read + CDK deploy permissions while still synthesizing cleanly offline with zero hardcoded secrets.
3. Executing `scripts/package_lambda.sh --check` validates offline workspace dependency resolution for `identity-client` without PyPI lookups, and `.github/workflows/deploy.yml` gates deployment on tests, `uv lock --check`, offline OpenAPI export, optional `cdk deploy`, `alembic upgrade head`, S3 sync, Lambda update, CloudFront invalidation, and post-deploy `/healthz` + `/.well-known/jwks.json` smoke checks with a safe skip guard when AWS secrets are unset.
4. Running `scripts/bootstrap_ssm.py --dry-run` validates and renders `/identity-service/prod/*` parameter names with generated Ed25519 JWKS JSON and redacted secret previews, and `docs/how-to/infra/index.md` documents the complete end-to-end go-live runbook.

## Linked User Stories

- [US-0010: Production SES Password Reset Email Delivery & Clickable Portal Links](../../user_stories/accepted/us-0010-production-ses-password-reset-email-delivery.md)
- [US-0011: Custom Domain TLS, Offline Workspace Packaging & Automated CI/CD Go-Live](../../user_stories/accepted/us-0011-custom-domain-tls-and-automated-cicd-go-live.md)

## Implementing Backlog Tasks

- `TASK-0015`: Production SES Email Wiring and Portal Reset Links (`identity`)
- `TASK-0016`: CDK Custom Domain, ACM TLS Certificate, Optional Route 53 Alias, and SES/CDK IAM (`infra`)
- `TASK-0017`: Offline-Workspace Lambda Packaging Script and Alembic + CDK CI/CD Pipeline (`infra`)
- `TASK-0018`: SSM Bootstrap Helper and Go-Live Runbook Documentation (`infra`)

---
id: '0011'
title: "Custom Domain TLS, Offline Workspace Packaging, and Automated CI/CD Go-Live"
status: Accepted
created: 2026-12-18
persona: "Devon"
target_bc: "infra"
feature: "FEAT-INFRA-02"
governing_prd: "PRD-0003"
scenarios:
  - "Attach auth.stephenmccray.com custom domain, ACM TLS certificate, and optional Route 53 alias to CloudFront in CDK"
  - "Package ARM64 Lambda bundle resolving local identity-client workspace package without PyPI lookup"
  - "Gate CI/CD workflow on tests, SpecOps health, CDK deploy, and Alembic migrations before Lambda rollout"
---

# US-0011 — Custom Domain TLS, Offline Workspace Packaging, and Automated CI/CD Go-Live

## Governing PRD
- [`PRD-0003: Production Go-Live on auth.stephenmccray.com & Automated CI/CD Pipeline`](../../product/shipped/prd-0003-auth-domain-go-live-and-cicd.md)

## User Story

**As** Devon (operating `auth.stephenmccray.com`),
**I want** CloudFront custom domain TLS wiring, offline UV workspace Lambda packaging, automated Alembic migrations, and an SSM parameter bootstrap tool wired into GitHub Actions,
**So that** merging to `main` deploys application, portal, infrastructure, and database schema updates safely and reliably.

## Acceptance Criteria

```gherkin
Scenario: Attach auth.stephenmccray.com custom domain, ACM TLS certificate, and optional Route 53 alias to CloudFront in CDK
  Given the CDK stack composition in "infra/lib/identity-service-stack.ts" built from "@srmccray/platform-cdk"
  When the stack configures custom domain support and IAM grants
  Then CloudFront accepts "domainNames" and an ACM certificate, optional Route 53 A/AAAA aliases are supported, Lambda is granted "ses:SendEmail", and zero secret values are embedded

Scenario: Package ARM64 Lambda bundle resolving local identity-client workspace package without PyPI lookup
  Given the repository workspace with "packages/identity-client" and "lambda_handler.py"
  When "scripts/package_lambda.sh --check" validates the packaging configuration
  Then third-party requirements are exported cleanly from the locked UV graph and workspace wheels are flagged for offline "--no-deps" installation without PyPI resolution

Scenario: Gate CI/CD workflow on tests, SpecOps health, CDK deploy, and Alembic migrations before Lambda rollout
  Given ".github/workflows/deploy.yml" and "scripts/bootstrap_ssm.py"
  When CI/CD verification checks and dry-run SSM parameter generation execute
  Then deployment is gated on tests, lockfile check, OpenAPI export, optional CDK deploy, Alembic upgrade, and safe AWS secret checks while SSM bootstrap redacts all secrets by default
```

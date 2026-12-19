---
id: '0018'
title: "AWS Preflight, Path-Scoped Deploys, and DB-Aware Smoke Checks"
status: Accepted
created: 2026-12-19
persona: "Devon"
target_bc: "infra"
feature: "FEAT-INFRA-05"
governing_prd: "PRD-0006"
scenarios:
  - "Verify DB and SSM readiness via /healthz?check_db=true with cold-start resilient retries before confirming Lambda live alias"
  - "Scope deploy.yml and deploy-pages.yml by changed paths so docs-only merges skip AWS rollouts"
  - "Run PR cdk diff replacement detection, IAM policy simulation, and multi-stage staging CDK synthesis"
---

# US-0018 — AWS Preflight, Path-Scoped Deploys, and DB-Aware Smoke Checks

## Governing PRD
- [`PRD-0006: Autonomous Delivery Hardening, AWS Preflight & Quality Gates`](../../product/accepted/prd-0006-autonomous-delivery-hardening-and-aws-preflight.md)

## User Story

**As** Devon (operating `auth.stephenmccray.com`),
**I want** post-deploy smoke checks to verify live DB/SSM connectivity, deploy workflows to run only relevant stages for changed paths, and PRs touching `infra/` to run `cdk diff` + IAM policy simulation with optional staging stack synthesis,
**So that** AWS IAM/CloudFormation bugs fail before merge, DB/SSM outages trigger automatic alias rollback, and docs PRs stop churning production.

## Acceptance Criteria

```gherkin
Scenario: Verify DB and SSM readiness via /healthz?check_db=true with cold-start resilient retries before confirming Lambda live alias
  Given "scripts/smoke_check.py" running against a target base URL
  When smoke checks execute after a Lambda container release
  Then "/healthz?check_db=true", "/.well-known/jwks.json", "/.well-known/openid-configuration", and "/" are all verified
  And a non-200 or DB-unhealthy response fails the check so the workflow rolls back the "live" alias automatically

Scenario: Scope deploy.yml and deploy-pages.yml by changed paths so docs-only merges skip AWS rollouts
  Given ".github/workflows/deploy.yml" and ".github/workflows/deploy-pages.yml"
  When a pull request modifying only "docs/project/**" merges to "main"
  Then "deploy.yml" skips CDK deploy, Alembic, S3 sync, ECR push, and CloudFront invalidation
  And "workflow_dispatch" remains able to trigger a full end-to-end deployment

Scenario: Run PR cdk diff replacement detection, IAM policy simulation, and multi-stage staging CDK synthesis
  Given "infra/bin/infra.ts" and "scripts/simulate_deploy_iam.py"
  When CDK synthesizes with "-c stage=staging" and the IAM simulator evaluates deploy actions
  Then CloudFormation targets "IdentityServiceStack-staging" with isolated names
  And "scripts/simulate_deploy_iam.py" checks every required deploy action and flags any denied permission before merge
```

---
id: '0012'
title: "Pre-Deploy Container Smoke, CDK Synthesis, and PostgreSQL Migration CI Gates"
status: Accepted
created: 2026-12-18
persona: "Devon"
target_bc: "infra"
feature: "FEAT-INFRA-03"
governing_prd: "PRD-0004"
scenarios:
  - "Build ARM64 Lambda package in the official runtime container, smoke-invoke lambda_handler.handler, and enforce zip size budget on pull requests"
  - "Compile TypeScript, synthesize CloudFormation offline, and assert rendered CDK templates in pull request CI"
  - "Verify Alembic upgrade and downgrade round-trips on PostgreSQL 16 and enforce 32-char single-head revision invariants"
  - "Serialize deployments with concurrency locks, widen CI path filters, and verify main branch protection"
---

# US-0012 — Pre-Deploy Container Smoke, CDK Synthesis, and PostgreSQL Migration CI Gates

## Governing PRD
- [`PRD-0004: Pre-Deploy Guardrails, Artifact & Migration Verification, and Release Hygiene`](../../product/shipped/prd-0004-pre-deploy-guardrails-and-release-reliability.md)

## User Story

**As** Devon (operating `auth.stephenmccray.com`),
**I want** pull request CI to build and smoke-test the real Lambda container artifact, synthesize and assert the CDK CloudFormation template, verify Alembic migrations against PostgreSQL 16, and protect `main` with serialized deploys and complete path filters,
**So that** deployment-breaking changes fail before merge instead of failing on `main`.

## Acceptance Criteria

```gherkin
Scenario: Build ARM64 Lambda package in the official runtime container, smoke-invoke lambda_handler.handler, and enforce zip size budget on pull requests
  Given a pull request targeting "main" and "scripts/package_lambda.sh"
  When the PR verification job in ".github/workflows/deploy.yml" builds the bundle inside "public.ecr.aws/lambda/python:3.13"
  Then packaging completes without missing container binaries or bind-mount cleanup errors
  And an in-container smoke invocation of "lambda_handler.handler" for "GET /healthz" returns status 200
  And the resulting archive stays within the configured compressed size budget

Scenario: Compile TypeScript, synthesize CloudFormation offline, and assert rendered CDK templates in pull request CI
  Given the CDK project under "infra/" and its test suite
  When PR CI executes TypeScript type-checking ("tsc --noEmit"), offline "cdk synth", and "aws-cdk-lib/assertions" tests
  Then CloudFormation compiles cleanly without AWS account lookups
  And template assertions verify API Gateway RouteSettings casing and route dependencies, CloudFront behaviors, IAM OIDC trust patterns, and zero hardcoded secrets

Scenario: Verify Alembic upgrade and downgrade round-trips on PostgreSQL 16 and enforce 32-char single-head revision invariants
  Given the Alembic migration scripts under "alembic/versions/"
  When PR CI executes "alembic upgrade head", "alembic downgrade base", and "alembic upgrade head" against a PostgreSQL 16 service container and runs migration invariant tests
  Then all migrations apply, revert, and re-apply cleanly on PostgreSQL
  And every revision ID is at most 32 characters with exactly one migration head

Scenario: Serialize deployments with concurrency locks, widen CI path filters, and verify main branch protection
  Given ".github/workflows/deploy.yml", ".github/workflows/ci.yml", and "scripts/verify_branch_protection.py"
  When CI workflow configuration and branch protection checks are inspected
  Then "deploy.yml" defines a non-cancelling "concurrency" group for production rollouts
  And "ci.yml" triggers verification on "infra/**", "portal/**", "alembic/**", and ".github/workflows/**" changes including ruff checks
  And "scripts/verify_branch_protection.py" reports required status checks on "main" without mutating secrets
```

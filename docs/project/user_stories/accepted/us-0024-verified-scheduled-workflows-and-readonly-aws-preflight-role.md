---
id: '0024'
title: "Verified Scheduled Workflows and Read-Only AWS Preflight Role"
status: Accepted
created: 2026-12-19
persona: "Devon"
target_bc: "infra"
feature: "FEAT-OPS-03"
governing_prd: "PRD-0008"
scenarios:
  - "All three scheduled workflows pass live workflow_dispatch dry-runs"
  - "CDK provisions a least-privilege read-only GitHubActionsPreflightRole outputting PreflightRoleArn"
---

# US-0024 — Verified Scheduled Workflows and Read-Only AWS Preflight Role

## Governing PRD
- [`PRD-0008: Operational Wiring Verification, Acyclic DDD Composition Root & Modularity Hygiene`](../../product/accepted/prd-0008-operational-wiring-clean-architecture-and-modularity.md)

## User Story

**As** Devon (operating `auth.stephenmccray.com` and CI/CD automation),
**I want** `canary.yml`, `mutation.yml`, and `dependency-audit.yml` dry-run and verified green on `main`, and a CDK-managed least-privilege read-only `GitHubActionsPreflightRole` (`PreflightRoleArn`),
**So that** scheduled jobs do not surprise us with failure emails and PR `cdk diff` + IAM simulation can be enabled safely with a single secret value.

## Acceptance Criteria

```gherkin
Scenario: All three scheduled workflows pass live workflow_dispatch dry-runs
  Given ".github/workflows/canary.yml", ".github/workflows/mutation.yml", and ".github/workflows/dependency-audit.yml"
  When each workflow is triggered manually via workflow_dispatch on "main"
  Then every scheduled workflow completes with conclusion "success"

Scenario: CDK provisions a least-privilege read-only GitHubActionsPreflightRole outputting PreflightRoleArn
  Given "infra/lib/deploy-role.ts" and "infra/lib/identity-service-stack.ts"
  When CDK synthesizes the stack and runs cdk-nag assertions
  Then "GitHubActionsPreflightRole" grants only read-only CloudFormation/IAM simulation/describe permissions
  And the stack exports "PreflightRoleArn" with zero write actions on S3, ECR, Lambda, or SSM
```

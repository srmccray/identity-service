---
id: '0061'
title: CDK Read-Only AWS Preflight Role and Optional Ops Variable Wiring
status: Complete
dependencies:
- TASK-0046
governing_adrs:
- ADR-0015
- ADR-0019
- ADR-0021
governing_prds:
- PRD-0008
governing_stories:
- US-0024
target_bc: infra
---

# TASK-0061: CDK Read-Only AWS Preflight Role and Optional Ops Variable Wiring

## Summary
Provision a least-privilege read-only GitHub Actions OIDC role inside `infra/lib/deploy-role.ts` (in a standalone infra PR per `AGENTS.md` invariant #4) so enabling PR `cdk diff` + IAM simulation requires only copying `PreflightRoleArn` into `AWS_PREFLIGHT_ROLE_ARN`:
1. Add `createGitHubPreflightRole()` in `infra/lib/deploy-role.ts` with read-only permissions (`cloudformation:Describe*`, `cloudformation:GetTemplate`, `sts:AssumeRole` limited to read-only/lookup CDK roles, `iam:SimulatePrincipalPolicy`, `iam:GetRole*`, `iam:ListRolePolicies`, `iam:ListAttachedRolePolicies`, `iam:GetPolicy*`). Zero write permissions on S3, ECR, Lambda, or SSM.
2. Export `PreflightRoleArn` in `infra/lib/identity-service-stack.ts`.
3. Add CDK template assertions and `cdk-nag` verification in `infra/tests/cdk-template.test.ts` and `infra/tests/stack.test.mjs`.
4. Confirm `cdk diff` adds only the new role/policy/output with zero replacements of existing resources.

## Definition of Done (Blackbox Frontdoor TDD)
1. `infra` typecheck, Node tests, 7/7 CDK + `cdk-nag` assertions, and prod + staging `cdk synth` pass cleanly.
2. Zero write actions (`s3:Put*`, `ecr:Put*`, `lambda:Update*`, `ssm:Put*`, `cloudfront:CreateInvalidation`) appear on `GitHubActionsPreflightRole`.
3. Live `cdk deploy` exports `PreflightRoleArn` cleanly with zero resource replacements.

## Acceptance Criteria

```gherkin
Scenario: CDK provisions a least-privilege read-only GitHubActionsPreflightRole outputting PreflightRoleArn
  Given "infra/lib/deploy-role.ts" and "infra/lib/identity-service-stack.ts"
  When CDK synthesizes the stack and runs cdk-nag assertions
  Then "GitHubActionsPreflightRole" grants only read-only CloudFormation/IAM simulation/describe permissions
  And the stack exports "PreflightRoleArn" with zero write actions on S3, ECR, Lambda, or SSM
```

## Hypothesis Invariant Properties
- Template assertions verify zero write actions exist across every policy statement attached to `GitHubActionsPreflightRole`.

## Mutation Testing Scope
- CDK TypeScript infrastructure verified via `aws-cdk-lib/assertions` and `cdk-nag`; excluded from `mutmut`.

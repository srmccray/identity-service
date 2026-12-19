---
id: '0046'
title: PR cdk diff, IAM Policy Simulator, and Multi-Stage Staging Stack
status: Complete
dependencies:
- TASK-0034
- TASK-0045
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0015
- ADR-0018
- ADR-0019
governing_prds:
- PRD-0006
governing_stories:
- US-0018
target_bc: infra
---

# TASK-0046: PR `cdk diff`, IAM Policy Simulator & Multi-Stage Staging Stack

## Summary
Close the AWS control-plane blind spot before merge: add `-c stage=staging` multi-stage support in `infra/bin/infra.ts` and `infra/lib/identity-service-stack.ts` (producing `IdentityServiceStack-staging` with non-conflicting ECR/Lambda/SSM prefixes and keeping `prod` default unchanged). Create `scripts/simulate_deploy_iam.py` listing every AWS IAM action required by `deploy.yml` and verifying permissions via `aws iam simulate-principal-policy` (with injected boto3 client for unit tests). Wire a PR preflight job in `.github/workflows/deploy.yml` gated on an optional read-only `AWS_PREFLIGHT_ROLE_ARN` secret that runs `cdk diff` (flagging CloudFormation replacements) and IAM simulation.

## Definition of Done (Blackbox Frontdoor TDD)
1. `infra/bin/infra.ts` supports `-c stage=prod|staging`, defaulting to `IdentityServiceStack` (`prod`) with zero breaking changes to existing production resource names.
2. `scripts/simulate_deploy_iam.py` enumerates every IAM action required by `deploy.yml` (including ECR repo-policy and Lambda container updates) and reports explicit denies with non-zero exit code.
3. Optional PR preflight job runs `cdk diff` + `simulate_deploy_iam.py` whenever `AWS_PREFLIGHT_ROLE_ARN` is configured and `infra/**` changes.
4. CDK template assertions, unit/property tests, and BDD checks pass cleanly (`<400` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Run PR cdk diff replacement detection, IAM policy simulation, and multi-stage staging CDK synthesis
  Given "infra/bin/infra.ts" and "scripts/simulate_deploy_iam.py"
  When CDK synthesizes with "-c stage=staging" and the IAM simulator evaluates deploy actions
  Then CloudFormation targets "IdentityServiceStack-staging" with isolated names
  And "scripts/simulate_deploy_iam.py" checks every required deploy action and flags any denied permission before merge
```

## Hypothesis Invariant Properties
- Simulation evaluator property: any single `explicitDeny` or `implicitDeny` decision causes `simulate_deploy_iam.py` to report `compliant=False` and exit non-zero.

## Mutation Testing Scope
- Target pure policy-decision evaluator in `scripts/simulate_deploy_iam.py` for >=80% mutant kill score under `mutmut`.

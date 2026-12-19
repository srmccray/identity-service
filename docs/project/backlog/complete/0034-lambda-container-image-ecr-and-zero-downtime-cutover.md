---
id: '0034'
title: Lambda Container Image, ECR Repository, and Zero-Downtime Cutover
status: Complete
dependencies:
- TASK-0024
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0011
- ADR-0015
- ADR-0017
- ADR-0018
governing_prds:
- PRD-0005
governing_stories:
- US-0015
target_bc: infra
---

# TASK-0034: Lambda Container Image, ECR Repository, and Zero-Downtime Cutover

## Summary
Replace zip-based Lambda packaging (`scripts/package_lambda.sh`) with a multi-stage ARM64 `Dockerfile` (`public.ecr.aws/lambda/python:3.13` + `uv --frozen`) and `.dockerignore`. Update `infra/lib/identity-service-stack.ts` and `infra/lib/deploy-role.ts` to provision a CDK-managed ECR repository (`identity-service-api`, retaining the latest 10 images), switch to `lambda.DockerImageFunction` (`ARM_64`) with a new/CloudFormation-managed function name (e.g., `identity-service-api-img`) and `LiveAlias` for zero-downtime `Zip` → `Image` cutover, grant least-privilege ECR push/pull IAM, and update `.github/workflows/deploy.yml` to smoke-invoke the ARM64 container image on PRs and push/promote via ECR on `main`.

## Definition of Done (Blackbox Frontdoor TDD)
1. Multi-stage ARM64 `Dockerfile` and `.dockerignore` build cleanly with `uv --frozen` and invoke `lambda_handler.handler` returning HTTP `200` on `GET /healthz`.
2. CDK provisions an ECR repository (`identity-service-api`) with a 10-image lifecycle rule, exports `EcrRepositoryUri` and `LambdaFunctionName`, switches to `lambda.DockerImageFunction` (`ARM_64`) with a non-conflicting function name and `LiveAlias`, and grants least-privilege ECR push/pull IAM to `GitHubActionsDeployRole`.
3. `deploy.yml` builds and smoke-tests the container image on PRs, pushes to ECR on `main` (reading `LambdaFunctionName` and `EcrRepositoryUri` from stack outputs rather than hardcoded names), publishes a version, promotes `live`, and preserves automatic rollback on deep smoke-check failure.
4. `infra` TypeScript check, offline `cdk synth`, `aws-cdk-lib/assertions` template tests, and `pytest-bdd` scenarios for `US-0015` pass cleanly (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Build ARM64 Lambda container image from Dockerfile and smoke-invoke lambda_handler.handler in pull request CI
  Given the multi-stage ARM64 "Dockerfile" based on "public.ecr.aws/lambda/python:3.13" using frozen uv dependencies
  When pull request CI builds the container image and smoke-invokes "lambda_handler.handler" for "GET /healthz"
  Then the image builds cleanly with no zip-packaging scripts or 35 MB zip ceiling
  And the in-container smoke invocation returns HTTP status 200

Scenario: Synthesize CDK DockerImageFunction with ECR lifecycle policy, zero-downtime cutover, and least-privilege ECR deploy IAM
  Given the CDK stack under "infra/lib/"
  When offline "cdk synth" and "aws-cdk-lib/assertions" tests execute
  Then the template defines an ECR repository retaining at most 10 images
  And the Lambda function uses PackageType "Image" on ARM64 with a non-conflicting function name and a "live" alias
  And the GitHub Actions deploy role grants least-privilege ECR push and pull permissions without wildcard admin policies
  And CloudFormation outputs export both "LambdaFunctionName" and "EcrRepositoryUri"
```

## Hypothesis Invariant Properties
- Property tests validate ECR lifecycle rule bounds and workflow/output parsing invariants (non-empty repository URI, function name decoupling, valid image tag formatting).

## Mutation Testing Scope
- CDK templates, Dockerfile, and YAML workflows verified via `aws-cdk-lib/assertions`, `tsc --noEmit`, offline `cdk synth`, and Python frontdoor tests; non-Python assets excluded from `mutmut`.

---
id: '0015'
title: "Lambda Container Images, Node 24 CI Workflows, and Live Diataxis Docs"
status: Accepted
created: 2026-12-19
persona: "Devon"
target_bc: "infra"
feature: "FEAT-INFRA-04"
governing_prd: "PRD-0005"
scenarios:
  - "Build ARM64 Lambda container image from Dockerfile and smoke-invoke lambda_handler.handler in pull request CI"
  - "Synthesize CDK DockerImageFunction with ECR lifecycle policy, zero-downtime cutover, and least-privilege ECR deploy IAM"
  - "Run Node 24-compatible GitHub Actions workflows and execute all portal Node test suites across CI, deploy, and pre-push"
  - "Build Diataxis static docs and OpenAPI reference for GitHub Pages without requiring spec-ops CLI on the runner"
---

# US-0015 — Lambda Container Images, Node 24 CI Workflows, and Live Diataxis Docs

## Governing PRD
- [`PRD-0005: Lambda Container Images, Downstream Integration Kit & Admin Operations Console`](../../product/accepted/prd-0005-container-lambda-integration-kit-and-admin-ops.md)

## User Story

**As** Devon (operating `auth.stephenmccray.com` on AWS serverless infrastructure),
**I want** Lambda deployments migrated to ARM64 container images in ECR with zero-downtime CloudFormation cutover, GitHub Actions upgraded to Node 24 with all Portal tests wired, and self-contained GitHub Pages documentation publishing,
**So that** packaging is standardized without zip-size ceilings, CI stays current with zero blind spots, and operator documentation is always live.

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

Scenario: Run Node 24-compatible GitHub Actions workflows and execute all portal Node test suites across CI, deploy, and pre-push
  Given ".github/workflows/ci.yml", ".github/workflows/deploy.yml", ".github/workflows/deploy-pages.yml", and "scripts/hooks/pre-push"
  When workflow definitions and hook scripts are validated
  Then all GitHub Actions references use Node 24-compatible major versions
  And all Portal Node test files under "portal/tests/" execute in CI, deploy verification, and local pre-push

Scenario: Build Diataxis static docs and OpenAPI reference for GitHub Pages without requiring spec-ops CLI on the runner
  Given the repository documentation under "docs/" and the self-contained docs build script
  When the GitHub Pages build executes on a runner without a pre-installed "spec-ops" binary
  Then the static site output directory contains rendered HTML pages for Diataxis guides and "openapi.json"
  And ".github/workflows/deploy-pages.yml" uploads and publishes the built site cleanly
```

---
id: '0010'
title: AWS CDK Serverless Stack (auth.stephenmccray.com, Edge-Cached JWKS, S3 Portal, and Mangum Lambda)
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0001
  - TASK-0008
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0010
  - ADR-0015
governing_prds:
  - PRD-0001
governing_stories:
  - US-0006
target_bc: infra
---

# TASK-0010: AWS CDK Serverless Stack (`auth.stephenmccray.com`, Edge-Cached JWKS, S3 Portal, and Mangum Lambda)

## Summary
Implement the low-cost AWS CDK infrastructure stack in `infra/` modeled after `movie-ranking`'s proven serverless topology: private S3 bucket + CloudFront OAC serving `portal/` at `auth.stephenmccray.com`, dedicated CloudFront cache behavior for `/.well-known/*` (`openid-configuration`, `jwks.json`), uncached `/v1/*` and `/oauth/*` behaviors routed to API Gateway HTTP API (with per-route auth throttling), ARM64 Python 3.13 Lambda (`FastAPI + Mangum`, X-Ray tracing, 30-day log retention, CloudWatch alarms), IAM least-privilege read access to `/identity-service/prod/*` SSM `SecureString` parameters, and GitHub OIDC deploy workflow.

## Definition of Done (Blackbox Frontdoor TDD)
1. `cdk synth` (outputting to `infra/.cdk.out/` excluded from scanners) produces a valid CloudFormation template with zero hardcoded secrets in Lambda environment blocks.
2. CloudFront behaviors separate static `portal/` assets, edge-cached `/.well-known/*`, and uncached `/v1/*` & `/oauth/*` API routes without rewriting API `403`/`404` responses to `index.html`.
3. API Gateway HTTP API enforces route-level throttling on `/v1/auth/*` and `/oauth/token`.
4. Verified via automated CDK assertions/template tests (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Synthesize serverless CDK stack with edge-cached JWKS and zero embedded secrets
  Given the AWS CDK stack configuration for "auth.stephenmccray.com"
  When CDK synthesis and template assertions execute
  Then CloudFront caches "/.well-known/*", S3 OAC hosts "portal/", Lambda uses ARM64 Python 3.13 with SSM permissions, and API errors are not rewritten to HTML
```

## Hypothesis Invariant Properties
- Synthesized Lambda environment blocks never contain secret parameter keys (`DATABASE_URL`, `SIGNING_PRIVATE_KEY`, `GOOGLE_CLIENT_SECRET`).

## Mutation Testing Scope
- `infra/` CDK stack behavior and IAM policy assertions.

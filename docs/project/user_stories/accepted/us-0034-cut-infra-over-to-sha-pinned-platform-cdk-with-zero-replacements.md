---
id: '0034'
title: "Cut infra over to SHA-pinned platform-cdk with zero replacements"
status: Accepted
created: 2026-12-24
persona: "Devon"
target_bc: "infra"
feature: "FEAT-INFRA-34"
governing_prd: "PRD-0011"
scenarios:
  - "The platform-cdk swap synthesizes identical templates and a zero-replacement live diff"
  - "Live auth.stephenmccray.com OIDC, JWKS, and database smoke checks pass after the cutover deploy"
---

# US-0034 — Cut infra over to SHA-pinned platform-cdk with zero replacements

## Governing PRD
- [`PRD-0011: Shared Platform CDK Cutover`](../../product/accepted/prd-0011-shared-platform-cdk-cutover.md)

## User Story

**As** Devon,
**I want** `IdentityServiceStack` composed from SHA-pinned `@srmccray/platform-cdk` factories instead of hand-written copies,
**So that** infrastructure fixes are shared with movie-ranking-v2, and the cutover itself changes nothing in production.

## Acceptance Criteria

```gherkin
Scenario: The platform-cdk swap synthesizes identical templates and a zero-replacement live diff
  Given infra/package.json pins @srmccray/platform-cdk by git+https 40-char SHA under ignore-scripts=true
  When Devon synthesizes IdentityServiceStack before and after the swap for prod, a non-prod stage, and with every optional input set
  Then every resource, property, and output is unchanged apart from CDK Metadata
  And cdk diff against the live stack with platform-ci aws-preflight --fail-on-replacement reports zero replacements and zero deletions

Scenario: Live auth.stephenmccray.com OIDC, JWKS, and database smoke checks pass after the cutover deploy
  Given the cutover is merged and deploy.yml has run on main
  When platform-ci smoke-check runs against https://auth.stephenmccray.com with OIDC and database checks
  Then OIDC discovery, JWKS, /healthz?check_db=true, and the portal return HTTP 200 without alias rollback
```

---
id: '0006'
title: "Hash-Chained Security Audit Trail, Webhook Outbox, and Serverless CDK Deployment"
status: Accepted
created: 2026-12-17
persona: "Devon"
target_bc: "audit"
feature: "FEAT-AUDIT-01"
governing_prd: "PRD-0001"
scenarios:
  - "Append tamper-evident hash-chained audit entries on every authentication and credential mutation"
  - "Deliver signed user.deleted webhooks reliably from a Postgres transactional outbox"
  - "Synthesize AWS CDK serverless stack with edge-cached JWKS and offline OpenAPI export"
---

# US-0006 — Hash-Chained Security Audit Trail, Webhook Outbox, and Serverless CDK Deployment

## Governing PRD
- [`PRD-0001: Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration`](../../product/accepted/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md)

## User Story

**As** Devon (operating `auth.stephenmccray.com`),
**I want** every security event recorded in a hash-chained Postgres audit log, account-deletion webhooks dispatched reliably without in-memory Lambda loss, and the AWS CDK stack synthesized cleanly,
**So that** `identity-service` runs securely at near-$0 idle cost with verifiable compliance integrity.

## Acceptance Criteria

```gherkin
Scenario: Append tamper-evident hash-chained audit entries on every authentication and credential mutation
  Given users register, authenticate, rotate tokens, and update credentials via public HTTP frontdoors
  When an operator queries GET "/v1/audit-events" and GET "/v1/audit-events/verify"
  Then each event links cryptographically to its predecessor's SHA-256 digest and "/v1/audit-events/verify" returns {"valid": true}
```

```gherkin
Scenario: Deliver signed user.deleted webhooks reliably from a Postgres transactional outbox
  Given a registered webhook subscriber for "movie-ranking-api"
  When a user deletes their account via DELETE "/v1/users/me"
  Then the account deletion, session revocation, audit record, and outbox event commit atomically
  And dispatching the outbox delivers an HMAC-SHA256 signed "user.deleted" event with the deleted user's "sub" UUID
```

```gherkin
Scenario: Synthesize AWS CDK serverless stack with edge-cached JWKS and offline OpenAPI export
  Given the repository configuration and FastAPI application
  When offline OpenAPI export and CDK stack synthesis run in CI
  Then deterministic "openapi.json" is emitted without a live database
  And the CloudFormation template defines S3 OAC for "portal/", CloudFront caching on "/.well-known/*", HTTP API throttling, and ARM64 Python 3.13 Lambda with SSM parameter permissions
```

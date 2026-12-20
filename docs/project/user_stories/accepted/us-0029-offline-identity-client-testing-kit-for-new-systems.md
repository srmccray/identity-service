---
id: '0029'
title: "Offline identity-client Testing Kit for New Systems"
status: Accepted
created: 2026-12-20
persona: "Nina"
target_bc: "sdk"
feature: "FEAT-DEVX-04"
governing_prd: "PRD-0009"
scenarios:
  - "Verifier accepts tokens minted by the local test issuer"
  - "Expired, wrong-audience, and wrong-key tokens are rejected"
  - "Signed webhook helper round-trips with the production verifier"
---

# US-0029 — Offline identity-client Testing Kit for New Systems

## Governing PRD
- [`PRD-0009: Local Developer Experience & Integration Sandbox`](../../product/accepted/prd-0009-local-developer-experience-and-integration-sandbox.md)

## User Story

As **Nina** and **Priya** (writing fast unit tests for a downstream FastAPI service),
**I want** an installable `identity_client.testing` module (packaged in `identity-client` `0.3.0`) with a local issuer, in-memory JWKS, token minting, webhook signer, and pytest fixtures,
**So that** my service's auth and RBAC tests run offline in milliseconds.

## Acceptance Criteria

```gherkin
Scenario: Verifier accepts tokens minted by the local test issuer
  Given a LocalIssuer and a JWTVerifier using its in-memory JWKS client
  When a token minted with role and permission claims
  Then the protected route returns 200 and the principal exposes those claims, with no network access

Scenario: Expired, wrong-audience, and wrong-key tokens are rejected
  Given a LocalIssuer and a verifier
  When tokens are minted expired, for another audience, and signed by a second issuer
  Then each request is rejected with 401

Scenario: Signed webhook helper round-trips with the production verifier
  Given a payload signed by the testing webhook signer
  When verify_webhook_signature checks it
  Then verification succeeds and a tampered body fails
```

---
id: '0005'
title: "Zero-DB Offline JWKS Token and Webhook Verification via identity-client FastAPI SDK"
status: Accepted
created: 2026-12-17
persona: "Priya"
target_bc: "sdk"
feature: "FEAT-SDK-01"
governing_prd: "PRD-0001"
scenarios:
  - "Verify EdDSA access tokens offline in a downstream FastAPI route with zero database queries"
  - "Refresh cached JWKS automatically on unknown kid during signing key rotation"
  - "Verify HMAC-SHA256 signed lifecycle webhooks and reject tampered or stale deliveries"
---

# US-0005 — Zero-DB Offline JWKS Token and Webhook Verification via `identity-client` FastAPI SDK

## Governing PRD
- [`PRD-0001: Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration`](../../product/accepted/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md)

## User Story

**As** Priya (building `movie-ranking` v2 on FastAPI + AWS Lambda),
**I want** an installable `identity-client` Python package providing a `CurrentPrincipal` FastAPI dependency and webhook signature verifier,
**So that** `movie-ranking` v2 authenticates API calls statelessly without hitting PostgreSQL and safely processes `user.deleted` cleanup webhooks.

## Acceptance Criteria

```gherkin
Scenario: Verify EdDSA access tokens offline in a downstream FastAPI route with zero database queries
  Given a downstream FastAPI app configured with "identity_client" targeting audience "movie-ranking-api"
  And JWKS public keys are cached in the verifier
  When a client calls a protected route with a valid EdDSA Bearer token for "movie-ranking-api"
  Then the route receives a typed Principal containing "sub", "email", "roles", and "amr" with zero outbound HTTP or DB calls
  And tokens with an expired "exp" or wrong "aud" return 401 Unauthorized
```

```gherkin
Scenario: Refresh cached JWKS automatically on unknown kid during signing key rotation
  Given identity-service rotates to a new Ed25519 key "kid-2" while retaining "kid-1" in "/.well-known/jwks.json"
  When a downstream route receives a token signed with unknown "kid-2"
  Then "identity_client" refreshes the JWKS endpoint once with rate-limited single-flight protection and validates the token cleanly
```

```gherkin
Scenario: Verify HMAC-SHA256 signed lifecycle webhooks and reject tampered or stale deliveries
  Given a webhook payload for event "user.deleted" signed with timestamp and HMAC-SHA256 header "X-Identity-Signature"
  When the downstream webhook endpoint validates the request via "verify_webhook_signature"
  Then authentic payloads within the replay window return a typed LifecycleWebhookEvent
  And tampered bodies or timestamps outside the tolerance window raise WebhookVerificationError
```

---
id: '0009'
title: identity-client FastAPI SDK (Zero-DB Cached JWKS Verifier and Signed Webhook Verifier)
status: Refined
created: 2026-12-17
dependencies: []
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0007
  - ADR-0014
  - ADR-0016
governing_prds:
  - PRD-0001
governing_stories:
  - US-0005
target_bc: sdk
---

# TASK-0009: `identity-client` FastAPI SDK (Zero-DB Cached JWKS Verifier and Signed Webhook Verifier)

## Summary
Implement the installable `packages/identity-client` Python package for `movie-ranking` v2 and future FastAPI services: `JWKSClient` with TTL caching + single-flight refresh on unknown `kid`, `CurrentPrincipal` FastAPI dependency verifying `EdDSA` (`Ed25519`) JWTs from `Authorization: Bearer` (or configurable BFF cookie + double-submit CSRF) against `iss`, `aud`, and `exp` with zero DB lookups, role/scope guard helpers (`require_scopes`, `require_roles`), and `verify_webhook_signature` validating `HMAC-SHA256` `X-Identity-Signature` headers + replay window for `user.deleted` / `user.updated` payloads.

## Definition of Done (Blackbox Frontdoor TDD)
1. Downstream FastAPI routes using `CurrentPrincipal` verify `EdDSA` JWTs offline against cached JWKS keys with zero outbound network or DB calls on cache hit.
2. Key rotation (`kid-1` -> `kid-2`) triggers a rate-limited JWKS refresh once and validates tokens seamlessly; expired, tampered, or wrong-`aud` tokens return `401 Unauthorized`.
3. `verify_webhook_signature` parses `t=<ts>,v1=<sig>` using constant-time `hmac.compare_digest` and rejects tampered payloads or stale timestamps outside the tolerance window.
4. Verified via blackbox FastAPI `TestClient` tests, `pytest-bdd` scenarios for `US-0005`, and Hypothesis JWT/HMAC tampering tests (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Statelessly verify EdDSA tokens and signed user.deleted webhooks in FastAPI
  Given a downstream FastAPI app mounted with identity_client CurrentPrincipal and webhook verifier
  When valid EdDSA tokens and signed user.deleted webhooks arrive
  Then routes receive typed Principal and LifecycleWebhookEvent objects with zero database queries and tampered inputs fail closed
```

## Hypothesis Invariant Properties
- `@given(...)`: Any bit-flip in JWT payload/signature, audience mismatch, clock expiry, or webhook payload/timestamp drift is deterministically rejected.

## Mutation Testing Scope
- `packages/identity-client/src/identity_client/` JWKS verifier, claim validator, and HMAC webhook verifier (`>=80%` mutant kill target).

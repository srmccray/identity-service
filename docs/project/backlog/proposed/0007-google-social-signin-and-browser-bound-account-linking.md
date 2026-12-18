---
id: '0007'
title: Google OIDC Social Sign-In and Browser-Bound Account Linking and Safe Unlinking
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0006
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0006
  - ADR-0013
  - ADR-0015
governing_prds:
  - PRD-0001
governing_stories:
  - US-0003
target_bc: authn
---

# TASK-0007: Google OIDC Social Sign-In and Browser-Bound Account Linking and Safe Unlinking

## Summary
Centralize and harden the Google OAuth/OIDC capabilities from `movie-ranking` v1 inside `src/authn/`: Postgres-backed single-use OAuth `state` nonces (with 5-minute TTL and optional OIDC transaction continuation), `GET /v1/auth/google/login` & `/callback` verifying Google ID tokens (`email_verified == true`), verified-email auto-linking or account creation, browser-session-bound explicit linking (`GET /v1/auth/google/link`), and lockout-safe unlinking (`DELETE /v1/users/me/identities/google` returning `409 Conflict` if no password or other login factor exists).

## Definition of Done (Blackbox Frontdoor TDD)
1. Google callback never appends tokens to redirect URLs; it establishes the `httpOnly` portal session (and completes pending OIDC client authorization when initiated from `/oauth/authorize`).
2. Link-flow callbacks verify that the active portal session cookie matches the `user_id` stored on the link `state` nonce (`session_mismatch` rejected with zero DB mutation).
3. Unlinking an external identity fails with `409 Conflict` when it would leave the user with zero remaining login methods.
4. Verified via `pytest-bdd` frontdoor scenarios with mocked upstream Google HTTP boundary (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Reject cross-session Google link hijacks and prevent last-factor lockout on unlink
  Given an authenticated Google-only user with "has_password": false
  When the user attempts DELETE "/v1/users/me/identities/google"
  Then HTTP 409 Conflict prevents account lockout
```

## Hypothesis Invariant Properties
- `@given(...)`: Account identity-method invariants guarantee every active user retains `>= 1` authentication factor (`has_password` or `len(linked_identities) >= 1`) across arbitrary link/unlink sequences.

## Mutation Testing Scope
- `src/authn/` external identity linking/unlinking domain policies and OAuth state validation (`>=80%` mutant kill target).

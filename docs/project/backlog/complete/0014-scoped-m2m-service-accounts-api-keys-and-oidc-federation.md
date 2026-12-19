---
id: '0014'
title: Scoped M2M Service Accounts and Rotatable API Keys
status: Complete
dependencies:
- TASK-0006
- TASK-0012
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0012
- ADR-0014
- ADR-0015
governing_prds:
- PRD-0002
governing_stories:
- US-0009
target_bc: authn
---

# TASK-0014: Scoped M2M Service Accounts and Rotatable API Keys

## Summary
Implement machine-to-machine authentication in `src/authn/` with Alembic migration `0008_authn_m2m_and_federation` (<= 32 chars): service account CRUD (`/v1/service-accounts`), OAuth2 `grant_type=client_credentials` token issuance, and prefix-tagged (`ids_live_...`), cryptographically hashed rotatable API keys (`POST /v1/service-accounts/{id}/api-keys`, `DELETE /v1/service-accounts/{id}/api-keys/{key_id}`) returning plaintext secrets once on `201 Created` with instant revocation (`401 Unauthorized`).

## Definition of Done (Blackbox Frontdoor TDD)
1. Alembic revision `0008_authn_m2m_and_federation` (`<= 32` chars) creates service accounts, API keys, and upstream federation config tables cleanly on SQLite and PostgreSQL 16.
2. API keys emit `ids_live_<prefix>_<secret>` once on `201 Created`, persist only the lookup prefix + cryptographic hash, never echo secrets in GET responses, and fail immediately (`401 Unauthorized`) once revoked or expired.
3. Token exchange enforces strict `aud`/scope subset validation against the service account's granted scopes.
4. All creation/revocation mutations append hash-chained security audit events.
5. Verified via `pytest-bdd` scenarios for `US-0009` and Hypothesis scope-subset invariants (`<400` lines target per file).

## Acceptance Criteria

```gherkin
Scenario: Issue and immediately revoke scoped M2M service account API keys
  Given Priya creates a service account for "movie-ranking-importer" with scope "movies:import"
  When Priya calls POST "/v1/service-accounts/{id}/api-keys"
  Then the response status is 201 returning the secret API key once
  And requesting scopes outside "movies:import" is rejected
  And revoking the key via DELETE "/v1/service-accounts/{id}/api-keys/{key_id}" causes subsequent token exchanges with that key to return 401 Unauthorized
```

## Hypothesis Invariant Properties
- `@given(...)`: Minted M2M token scopes are always a strict subset of the service account's granted scopes and revoked keys never authenticate across randomized timestamps.

## Mutation Testing Scope
- `src/authn/service_accounts.py` API key prefix/hash verifier and scope intersection logic (`>=80%` mutant kill target under `mutmut`).

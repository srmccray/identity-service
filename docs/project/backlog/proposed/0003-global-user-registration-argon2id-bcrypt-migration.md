---
id: '0003'
title: Global User Registration, Argon2id + Bcrypt Upgrade, and Movie-Ranking v1 Migration API
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0001
  - TASK-0002
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0006
  - ADR-0007
  - ADR-0014
  - ADR-0016
governing_prds:
  - PRD-0001
governing_stories:
  - US-0001
target_bc: identity
---

# TASK-0003: Global User Registration, Argon2id + Bcrypt Upgrade, and Movie-Ranking v1 Migration API

## Summary
Implement global user identity in `src/identity/`: `POST /v1/users` registration (normalized lowercase email, Argon2id hashing via `argon2-cffi`, `409 Conflict` on duplicate email, zero organization required), `GET /v1/users/me` (`id`, `email`, `email_verified`, `has_password`, `linked_identities`), transparent verification + on-login upgrade of legacy `$2a$/$2b$` `bcrypt` hashes, and an admin migration import endpoint (`POST /v1/admin/migrations/users`) preserving `movie-ranking` v1 `UUID`s, `bcrypt` hashes, and `google_id` bindings.

## Definition of Done (Blackbox Frontdoor TDD)
1. `POST /v1/users` creates a global user with Argon2id password hash and never leaks secret/hash fields in responses.
2. `POST /v1/admin/migrations/users` idempotently imports `movie-ranking` v1 user records preserving exact `UUID` (`sub`) values so `rankings.user_id` rows remain valid.
3. Verifying a legacy `$2b$` password upgrades the stored hash in-place to Argon2id and emits an audit event.
4. Verified via `pytest-bdd` scenarios for `US-0001` and Hypothesis email/credential normalization tests (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Import movie-ranking v1 bcrypt user preserving UUID and upgrade hash on login
  Given a movie-ranking v1 user imported with original UUID and "$2b$12$" bcrypt hash
  When the user authenticates with their original password
  Then authentication succeeds with matching "sub" UUID and upgrades storage to Argon2id
```

## Hypothesis Invariant Properties
- `@given(...)`: Case/whitespace variations of valid emails normalize idempotently and never collide silently or expose credential hashes in serialized DTOs.

## Mutation Testing Scope
- `src/identity/domain/` user aggregate, email normalization, and dual Argon2id/bcrypt password verifier (`>=80%` mutant kill target).

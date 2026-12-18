---
id: '0004'
title: Password Lifecycle (Set, Change, Single-Use Reset) and Account Deletion Webhooks
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0003
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0006
  - ADR-0014
  - ADR-0015
  - ADR-0016
governing_prds:
  - PRD-0001
governing_stories:
  - US-0001
  - US-0006
target_bc: identity
---

# TASK-0004: Password Lifecycle (Set, Change, Single-Use Reset) and Account Deletion Webhooks

## Summary
Close the credential lifecycle gaps identified in `movie-ranking` v1: allow Google-born accounts (`has_password: false`) to set an initial password (`POST /v1/users/me/password`), allow existing password users to change passwords (revoking other sessions), implement Postgres-persisted single-use SHA-256-hashed forgot-password reset tokens (`POST /v1/auth/password-reset/request` & `/confirm`) via pluggable email port (SES/console), and implement `DELETE /v1/users/me` queuing a signed `user.deleted` outbox webhook for downstream cascade cleanup.

## Definition of Done (Blackbox Frontdoor TDD)
1. OAuth-born accounts with `has_password: false` can set a password; password users must supply `current_password` to change theirs.
2. Reset tokens are stored hashed in PostgreSQL with strict TTL and single-use consumption (`400 Bad Request` on replay or expiry), without email-enumeration leaks on `/request`.
3. `DELETE /v1/users/me` atomically tombstones/deletes identity credentials, revokes sessions, logs an audit record, and enqueues `user.deleted` in the webhook outbox.
4. Verified via `pytest-bdd` frontdoor tests and Hypothesis token-expiry invariants (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Set password on OAuth-born account and emit user.deleted webhook on account deletion
  Given an authenticated user with "has_password": false
  When the user sets a password via POST "/v1/users/me/password" and later deletes their account via DELETE "/v1/users/me"
  Then password login works prior to deletion and deletion queues a signed "user.deleted" outbox event
```

## Hypothesis Invariant Properties
- `@given(...)`: Password-reset token state transitions are strictly monotonic (pending -> consumed/expired) and never permit reuse across concurrent/replayed confirmation attempts.

## Mutation Testing Scope
- `src/identity/` password-reset token state machine and account-deletion lifecycle handler (`>=80%` mutant kill target).

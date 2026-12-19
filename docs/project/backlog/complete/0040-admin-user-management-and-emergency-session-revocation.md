---
id: '0040'
title: Admin User Management and Emergency Session Revocation APIs
status: Complete
dependencies:
- TASK-0003
- TASK-0006
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0016
governing_prds:
- PRD-0005
governing_stories:
- US-0017
target_bc: identity
---

# TASK-0040: Admin User Management and Emergency Session Revocation APIs

## Summary
Add operator-facing user containment APIs protected by `X-Admin-Key`: `GET /v1/admin/users` (paginated email substring search and `is_active` filter), `PATCH /v1/admin/users/{user_id}` (toggle `is_active` using the existing `UserModel.is_active` column in `src/identity/models.py`—no Alembic migration required), and `POST /v1/admin/users/{user_id}/revoke-sessions` (emergency kill-switch revoking all portal and refresh sessions). Ensure disabled users (`is_active == False`) are blocked across password login, refresh token exchange, and OIDC `/oauth/authorize` until re-enabled, with hash-chained audit events recorded on every action.

## Definition of Done (Blackbox Frontdoor TDD)
1. Zero Alembic migration is added (`UserModel.is_active` already exists in `src/identity/models.py`).
2. `GET /v1/admin/users` supports `search`, `is_active`, `limit`, and `offset` without exposing `password_hash`.
3. `PATCH /v1/admin/users/{user_id}` disables/re-enables accounts, revokes active sessions upon disable, emits an audit event, and blocks disabled users on login, refresh exchange, and `/oauth/authorize`.
4. `POST /v1/admin/users/{user_id}/revoke-sessions` invalidates all active portal and refresh sessions for the user and appends an audit event.
5. Frontdoor pytest, Hypothesis, and BDD tests pass cleanly (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Search users, disable or re-enable accounts with login and token enforcement, and force-revoke all user sessions
  Given an active user account with active portal and refresh sessions
  When an admin searches "GET /v1/admin/users", disables the account via "PATCH /v1/admin/users/{user_id}", or posts to "/v1/admin/users/{user_id}/revoke-sessions"
  Then disabled users are rejected on password login, refresh token exchange, and OIDC authorize until re-enabled
  And emergency session revocation invalidates all portal and refresh sessions and appends an audit event
  And no new database migration is required because "users.is_active" already exists
```

## Hypothesis Invariant Properties
- State transition invariant: toggling `is_active` from `True` → `False` → `True` preserves `id`, `email`, and linked identities while deterministically blocking access during the disabled interval.
- Redaction invariant: admin user responses never contain `password_hash` or session tokens.

## Mutation Testing Scope
- Target admin user query/disable/revocation logic in `src/identity/` and active-account guards in `src/authn/` for >=80% mutant kill score under `mutmut`.

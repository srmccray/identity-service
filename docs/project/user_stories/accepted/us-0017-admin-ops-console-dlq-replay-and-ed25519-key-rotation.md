---
id: '0017'
title: "Admin Operations Console, Webhook DLQ Replay, and Ed25519 Key Rotation"
status: Accepted
created: 2026-12-19
persona: "Devon"
target_bc: "audit"
feature: "FEAT-OPS-01"
governing_prd: "PRD-0005"
scenarios:
  - "Filter audit events by subject and time window, manage webhook endpoints, and replay failed outbox DLQ deliveries"
  - "Search users, disable or re-enable accounts with login and token enforcement, and force-revoke all user sessions"
  - "Rotate Ed25519 signing keys with overlapping verification and safely prune retired keys via CLI"
  - "Operate audit, webhook DLQ, user containment, and OIDC client tabs from the Hosted Portal /admin console using sessionStorage-only credentials"
---

# US-0017 — Admin Operations Console, Webhook DLQ Replay, and Ed25519 Key Rotation

## Governing PRD
- [`PRD-0005: Lambda Container Images, Downstream Integration Kit & Admin Operations Console`](../../product/accepted/prd-0005-container-lambda-integration-kit-and-admin-ops.md)

## User Story

**As** Devon (operating security, reliability, and incident response for `auth.stephenmccray.com`),
**I want** filtered audit search and webhook DLQ replay APIs, admin user disable and emergency session-revocation controls, an overlapping `Ed25519` key rotation CLI, and a Hosted Portal `/admin` operations console,
**So that** day-two operations and security incidents can be handled quickly through audited frontdoors instead of manual database access.

## Acceptance Criteria

```gherkin
Scenario: Filter audit events by subject and time window, manage webhook endpoints, and replay failed outbox DLQ deliveries
  Given recorded audit events and a failed webhook outbox delivery
  When an admin queries "GET /v1/audit-events" with "subject_id", "since", "until", and "order=desc", updates or deletes a webhook via "/v1/admin/webhooks/{id}", lists outbox items by status, and posts to "/v1/admin/webhooks/outbox/{id}/replay"
  Then audit events return matching records in the requested order
  And webhook endpoint mutations succeed with redacted secrets
  And replaying a failed outbox delivery resets it for delivery so dispatch can retry it

Scenario: Search users, disable or re-enable accounts with login and token enforcement, and force-revoke all user sessions
  Given an active user account with active portal and refresh sessions
  When an admin searches "GET /v1/admin/users", disables the account via "PATCH /v1/admin/users/{user_id}", or posts to "/v1/admin/users/{user_id}/revoke-sessions"
  Then disabled users are rejected on password login, refresh token exchange, and OIDC authorize until re-enabled
  And emergency session revocation invalidates all portal and refresh sessions and appends an audit event
  And no new database migration is required because "users.is_active" already exists

Scenario: Rotate Ed25519 signing keys with overlapping verification and safely prune retired keys via CLI
  Given an existing keyring JSON payload with active key "kid-prod-1"
  When an operator runs "scripts/rotate_signing_key.py" with "--new-kid kid-prod-2" in "--dry-run" and "--apply" modes, and later attempts to prune keys with "--prune-kid"
  Then rotation activates "kid-prod-2" while keeping "kid-prod-1" in the JWKS keyring for overlapping verification
  And pruning refuses to remove the active key or leave fewer than one key in the keyring

Scenario: Operate audit, webhook DLQ, user containment, and OIDC client tabs from the Hosted Portal /admin console using sessionStorage-only credentials
  Given an operator navigating to "/admin" in the Hosted Portal SPA
  When the operator enters "<admin-key>" and interacts with the Audit Log, Webhooks/DLQ, Users, and OIDC Clients tabs
  Then the console stores the admin key exclusively in "sessionStorage" and clears it on lock
  And never writes the admin key to "localStorage", cookies, or hardcoded source constants
```

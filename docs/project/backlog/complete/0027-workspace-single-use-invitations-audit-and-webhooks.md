---
id: '0027'
title: Workspace Single-Use Invitations, Audit Events, and Removal Webhooks
status: Complete
dependencies:
- TASK-0011
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0015
- ADR-0016
governing_prds:
- PRD-0002
governing_stories:
- US-0007
target_bc: tenants
---

# TASK-0027: Workspace Single-Use Invitations, Audit Events, and Removal Webhooks

## Summary
Extend `src/tenants/` with Postgres-persisted single-use hashed invitation tokens (`POST /v1/workspaces/{id}/invitations`, `GET /v1/workspaces/{id}/invitations`, `DELETE /v1/workspaces/{id}/invitations/{invite_id}`, `POST /v1/workspaces/invitations/accept`), expiry and replay rejection (`400 Bad Request`), hash-chained audit events (`workspace.member_added`, `workspace.member_removed`), and transactional outbox delivery of signed `workspace.member_removed` webhooks.

## Definition of Done (Blackbox Frontdoor TDD)
1. Invitation tokens are generated cryptographically, stored strictly as SHA-256 hashes with expiry timestamps, and returned once on `201 Created`.
2. Accepting a valid invitation grants the specified workspace role (`200 OK`) and atomically appends a `workspace.member_added` audit event.
3. Replaying a consumed token, using an expired token, or accepting with a mismatched email returns `400 Bad Request`.
4. Removing a member atomically appends a `workspace.member_removed` audit record and enqueues a signed webhook outbox event verifiable via `identity_client.webhooks`.
5. Verified via `pytest-bdd` scenarios for `US-0007` and Hypothesis invitation-token lifecycle invariants (`<400` lines target per file).

## Acceptance Criteria

```gherkin
Scenario: Invite a member via single-use invitation token and accept membership
  Given Marcus creates an invitation via POST "/v1/workspaces/{workspace_id}/invitations" for "elena@example.com" with role "editor"
  When Elena accepts the invitation via POST "/v1/workspaces/invitations/accept" with the token
  Then the response status is 200 and Elena appears in GET "/v1/workspaces/{workspace_id}/members" with role "editor"
  And replaying the consumed invitation token returns 400 Bad Request
```

## Hypothesis Invariant Properties
- `@given(...)`: Consumed or expired invitation tokens never grant membership on replay across arbitrary sequences of accept/revoke operations.

## Mutation Testing Scope
- `src/tenants/invitations.py` token hashing, expiry, and single-use acceptance rules (`>=80%` mutant kill target under `mutmut`).

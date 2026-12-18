---
id: '0011'
title: Optional Shared Workspaces, Single-Use Invitations, and Membership Isolation
status: Proposed
created: 2026-12-17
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
  - PRD-0002
governing_stories:
  - US-0007
target_bc: tenants
---

# TASK-0011: Optional Shared Workspaces, Single-Use Invitations, and Membership Isolation

## Summary
Implement Milestone 2 collaborative groups in `src/tenants/`: optional workspace creation (`POST /v1/workspaces` for Household Watchlists, Movie Clubs, or B2B Tenants) assigning `owner` to the creator without disrupting personal workspace-free accounts, Postgres-persisted single-use invitation tokens (`POST /v1/workspaces/{id}/invitations` & `/accept`), member listing/removal, and strict workspace membership boundary enforcement (`403 Forbidden` for non-members).

## Definition of Done (Blackbox Frontdoor TDD)
1. Personal users without any workspace continue signing into `movie-ranking` v2 unimpeded; users can create/join multiple workspaces.
2. Single-use invitation tokens expire cleanly and reject replays with `400 Bad Request`.
3. Non-member requests against `/v1/workspaces/{id}/*` return `403 Forbidden` with zero data leakage and emit audit/webhook events on membership removal.
4. Verified via `pytest-bdd` scenarios for `US-0007` and Hypothesis workspace-isolation tests (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Create optional workspace, accept single-use invite, and block non-member access
  Given Marcus creates workspace "friday-movie-club" and invites Elena
  When Elena accepts the invitation token and an unrelated user queries workspace members
  Then Elena becomes a member, token replay returns 400, and the unrelated user receives 403 Forbidden
```

## Hypothesis Invariant Properties
- `@given(...)`: Disjoint principal/workspace graphs never return cross-workspace member records and always preserve `>= 1` `owner` per active workspace.

## Mutation Testing Scope
- `src/tenants/domain/` workspace aggregate, last-owner guard, and invitation token lifecycle (`>=80%` mutant kill target).

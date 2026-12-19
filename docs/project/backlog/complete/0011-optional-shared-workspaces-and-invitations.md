---
id: '0011'
title: Optional Shared Workspaces, Memberships, and Isolation
status: Complete
dependencies:
- TASK-0003
- TASK-0006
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

# TASK-0011: Optional Shared Workspaces, Memberships, and Isolation

## Summary
Implement the core workspace and membership vertical slice in `src/tenants/` with Alembic migration `0005_tenants_workspaces` (<= 32 chars): optional workspace creation (`POST /v1/workspaces`, `GET /v1/workspaces`), member listing and removal (`GET /v1/workspaces/{id}/members`, `DELETE /v1/workspaces/{id}/members/{user_id}`), last-owner protection, and strict `403 Forbidden` isolation for non-members—without forcing organization creation on personal users.

## Definition of Done (Blackbox Frontdoor TDD)
1. Alembic revision `0005_tenants_workspaces` (`<= 32` chars) creates `workspaces` and `workspace_memberships` cleanly with `upgrade`/`downgrade` round-trips on SQLite and PostgreSQL 16.
2. Personal users with zero workspaces continue signing into `movie-ranking` v2 unimpeded; users can create and belong to multiple workspaces.
3. Creating a workspace assigns the creator the `owner` membership (`201 Created`); removing the last active owner is rejected (`400 Bad Request`).
4. Non-member requests against `/v1/workspaces/{id}/*` return `403 Forbidden` with zero member or metadata leakage.
5. Verified via `pytest-bdd` scenarios for `US-0007` and Hypothesis workspace-isolation tests (`<400` lines target per file).

## Acceptance Criteria

```gherkin
Scenario: Create an optional shared workspace without disrupting personal workspace-free usage
  Given Marcus holds a global user account
  When Marcus sends POST "/v1/workspaces" with name "Friday Movie Club" and slug "friday-movie-club"
  Then the response status is 201 and Marcus is assigned the "owner" membership
  And Marcus can still authenticate in his personal context without a workspace filter

Scenario: Enforce strict workspace isolation against non-member cross-workspace requests
  Given a user who is not a member of workspace "friday-movie-club"
  When that user requests GET "/v1/workspaces/{workspace_id}/members"
  Then the response status is 403 Forbidden with zero workspace member data exposed
```

## Hypothesis Invariant Properties
- `@given(...)`: Disjoint principal/workspace graphs never return cross-workspace member records and always preserve `>= 1` `owner` per active workspace.

## Mutation Testing Scope
- `src/tenants/domain.py` workspace aggregate, slug normalization, and last-owner guard (`>=80%` mutant kill target under `mutmut`).

---
id: '0012'
title: Workspace and Application RBAC Roles and Deterministic Policy Evaluation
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
- US-0008
target_bc: authz
---

# TASK-0012: Workspace and Application RBAC Roles and Deterministic Policy Evaluation

## Summary
Implement fine-grained authorization in `src/authz/` with Alembic migration `0006_authz_rbac_roles` (<= 32 chars): built-in workspace roles (`owner`, `admin`, `editor`, `viewer`), custom `resource:action` role definitions (`POST /v1/workspaces/{id}/roles`, `GET /v1/workspaces/{id}/roles`), role binding assignment onto workspace members, application-level roles (e.g., `platform:admin`), and deterministic default-deny permission evaluation at `POST /v1/authz/evaluate`.

## Definition of Done (Blackbox Frontdoor TDD)
1. Alembic revision `0006_authz_rbac_roles` (`<= 32` chars) creates RBAC role and binding tables cleanly on SQLite and PostgreSQL 16.
2. Owners/admins can define custom `resource:action` roles and bind them to members within a workspace without leaking across workspaces.
3. `POST /v1/authz/evaluate` deterministically returns `{"allowed": true | false}` with strict default-deny semantics.
4. Verified via `pytest-bdd` scenarios for `US-0008` and Hypothesis set-algebra RBAC invariants (`<400` lines target per file).

## Acceptance Criteria

```gherkin
Scenario: Define built-in and custom resource-action roles scoped to a workspace or client app
  Given Marcus is an "owner" of workspace "friday-movie-club"
  When Marcus creates a custom role "curator" with permissions ["watchlist:read", "watchlist:write"] via POST "/v1/workspaces/{workspace_id}/roles"
  And assigns "curator" to Elena
  Then GET "/v1/workspaces/{workspace_id}/members" reflects Elena's "curator" role binding

Scenario: Evaluate custom workspace role permissions with default-deny semantics
  Given Elena holds role "curator" with ["watchlist:read", "watchlist:write"] in "friday-movie-club"
  When a service calls POST "/v1/authz/evaluate" for Elena on "watchlist:write" and "watchlist:delete"
  Then "watchlist:write" returns {"allowed": true} and "watchlist:delete" returns {"allowed": false}
```

## Hypothesis Invariant Properties
- `@given(...)`: Policy evaluation satisfies default-deny, monotonic permission union across assigned roles, and complete workspace disjointness (roles in workspace A never authorize actions in workspace B).

## Mutation Testing Scope
- `src/authz/domain.py` role-binding resolver and permission evaluator (`>=80%` mutant kill target under `mutmut`).

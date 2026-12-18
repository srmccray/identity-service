---
id: '0012'
title: Workspace and Application RBAC Roles and Deterministic Policy Evaluation
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0011
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0006
  - ADR-0007
  - ADR-0016
governing_prds:
  - PRD-0002
governing_stories:
  - US-0008
target_bc: authz
---

# TASK-0012: Workspace and Application RBAC Roles and Deterministic Policy Evaluation

## Summary
Implement fine-grained authorization in `src/authz/`: built-in workspace roles (`owner`, `admin`, `editor`, `viewer`), custom `resource:action` role definitions (`POST /v1/workspaces/{id}/roles`), application-level roles (e.g., `platform:admin`), compact workspace role claims in `EdDSA` access tokens, and `POST /v1/authz/evaluate` deterministic permission evaluation.

## Definition of Done (Blackbox Frontdoor TDD)
1. Built-in and custom `resource:action` roles bind to human members and service accounts within a workspace or client application.
2. `POST /v1/authz/evaluate` deterministically returns `{"allowed": true | false}` with default-deny semantics.
3. Workspace-scoped OIDC token requests embed active workspace role claims verifiable offline by `identity-client`.
4. Verified via `pytest-bdd` scenarios for `US-0008` and Hypothesis set-algebra RBAC invariants (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Evaluate custom workspace role permissions with default-deny semantics
  Given Elena is assigned role "curator" granting ["watchlist:read", "watchlist:write"]
  When POST "/v1/authz/evaluate" checks "watchlist:write" and "watchlist:delete"
  Then "watchlist:write" is allowed and "watchlist:delete" is denied
```

## Hypothesis Invariant Properties
- `@given(...)`: Policy evaluation satisfies default-deny, monotonic permission union across assigned roles, and complete workspace disjointness (roles in workspace A never authorize actions in workspace B).

## Mutation Testing Scope
- `src/authz/domain/` role-binding resolver and permission evaluator (`>=80%` mutant kill target).

---
id: '0028'
title: Workspace-Scoped JWT Claims and SDK Offline RBAC Verifier
status: Complete
dependencies:
- TASK-0012
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0014
- ADR-0016
governing_prds:
- PRD-0002
governing_stories:
- US-0008
target_bc: sdk
---

# TASK-0028: Workspace-Scoped JWT Claims and SDK Offline RBAC Verifier

## Summary
Propagate active workspace context and RBAC claims (`ws_id`, `ws_role`, `perms`) in `EdDSA`-signed access tokens minted by `src/authn/` when a workspace context is requested (preserving zero workspace claims for personal tokens), and extend `packages/identity-client` (`CurrentPrincipal` + `require_permission(...)` FastAPI dependency) to verify workspace roles and `resource:action` permissions completely offline with zero database lookups.

## Definition of Done (Blackbox Frontdoor TDD)
1. Personal OIDC tokens remain unaffected (no forced `ws_id`); workspace-scoped token requests emit `ws_id`, `ws_role`, and compact sorted `perms` claims only for verified memberships (rejecting non-member workspace requests with `403 Forbidden`).
2. `identity_client.models.CurrentPrincipal` exposes typed `ws_id`, `ws_role`, and `perms` fields while remaining backward-compatible with Milestone 1 tokens.
3. `identity_client.fastapi_dep.require_permission("watchlist:write")` enforces offline permission checks returning HTTP `403 Forbidden` when missing.
4. Verified via `pytest-bdd` scenarios for `US-0008` and Hypothesis JWT claim round-trip invariants (`<400` lines target per file).

## Acceptance Criteria

```gherkin
Scenario: Verify workspace-scoped JWT role and permission claims offline in identity-client
  Given Elena requests a workspace-scoped token for "friday-movie-club" with role "curator"
  When a FastAPI route protected by require_permission("watchlist:write") and require_permission("watchlist:delete") verifies the EdDSA JWT offline
  Then "watchlist:write" succeeds with CurrentPrincipal.ws_role == "curator"
  And "watchlist:delete" returns HTTP 403 Forbidden with zero database lookups
```

## Hypothesis Invariant Properties
- `@given(...)`: Token claim serialization deduplicates and sorts `perms`, never leaks permissions from another workspace, and `require_permission` denies any permission outside `principal.perms`.

## Mutation Testing Scope
- `packages/identity-client/src/identity_client/verifier.py` and `fastapi_dep.py` RBAC helpers (`>=80%` mutant kill target under `mutmut`).

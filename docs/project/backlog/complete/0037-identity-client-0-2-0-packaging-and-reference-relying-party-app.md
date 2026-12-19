---
id: '0037'
title: identity-client 0.2.0 Packaging and Reference Relying-Party App
status: Complete
dependencies:
- TASK-0028
- TASK-0036
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0011
- ADR-0013
- ADR-0014
governing_prds:
- PRD-0005
governing_stories:
- US-0016
target_bc: sdk
---

# TASK-0037: `identity-client` `0.2.0` Packaging and Reference Relying-Party App

## Summary
Bump `packages/identity-client/pyproject.toml` to version `0.2.0` (exporting Milestone 2 `ws_id`, `ws_role`, `perms`, and `require_permission(...)` cleanly) and verify reproducible `uv build` wheel/sdist generation. Create a self-contained minimal FastAPI reference relying-party app (`examples/reference-app/`) proving the complete downstream contract without `movie-ranking` v2: OIDC Authorization Code + S256 PKCE login initiation/callback, offline `CurrentPrincipal` JWKS verification, `require_permission(...)` route gating, and signed `user.deleted` webhook verification.

## Definition of Done (Blackbox Frontdoor TDD)
1. `packages/identity-client/pyproject.toml` is bumped to `0.2.0` with public exports and `CHANGELOG`/version metadata aligned, and `uv build --package identity-client` succeeds cleanly.
2. `examples/reference-app/` provides a runnable FastAPI app demonstrating OIDC S256 PKCE login/callback, offline JWKS `CurrentPrincipal` verification, `require_permission(...)` RBAC gating, and signed `user.deleted` webhook verification.
3. Automated tests exercise the reference app end-to-end against an in-process `identity-service` ASGI app with zero private mocks (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Build identity-client 0.2.0 and verify the full OIDC, RBAC, and webhook contract via the reference relying-party app
  Given "packages/identity-client" at version "0.2.0" and "examples/reference-app/"
  When the SDK package is built with "uv build" and the reference app test suite executes
  Then wheel and sdist artifacts build cleanly at version "0.2.0"
  And the reference FastAPI app completes OIDC Authorization Code plus S256 PKCE login, offline JWKS "CurrentPrincipal" verification, "require_permission" enforcement, and signed "user.deleted" webhook verification
```

## Hypothesis Invariant Properties
- PKCE verifier/challenge and state nonce properties ensure valid S256 pairs always verify and tampered challenges or mismatched states are deterministically rejected.

## Mutation Testing Scope
- Target reference app auth/PKCE helpers and `packages/identity-client/src/identity_client/` RBAC/verifier modules for >=80% mutant kill score under `mutmut`.

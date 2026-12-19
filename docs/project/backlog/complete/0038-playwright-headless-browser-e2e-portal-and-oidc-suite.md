---
id: '0038'
title: Playwright Headless Browser E2E Suite for Portal and OIDC Flows
status: Complete
dependencies:
- TASK-0035
- TASK-0037
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0011
- ADR-0013
governing_prds:
- PRD-0005
governing_stories:
- US-0016
target_bc: portal
---

# TASK-0038: Playwright Headless Browser E2E Suite for Portal and OIDC Flows

## Summary
Add `playwright` as a dev-only dependency (explicitly approved per ADR-0011 on 2026-12-19, zero Lambda runtime impact) and author real headless Chromium E2E tests under `tests/e2e/` fulfilling ADR-0006. Tests spin up a real local `uvicorn` instance serving the production `portal/` SPA and FastAPI backend backed by an isolated temp SQLite database, exercising registration/login, full OIDC + S256 PKCE browser redirect loop, `/workspaces` creation/switching and `?invite=` acceptance, TOTP enrollment + `/mfa-challenge` step-up, and `/account` session revocation.

## Definition of Done (Blackbox Frontdoor TDD)
1. `playwright` is added strictly under `[dependency-groups].dev` in `pyproject.toml` (excluded from Lambda container runtime dependencies).
2. `tests/e2e/` launches a real ephemeral-port `uvicorn` server with `identity-service` + `portal/` SPA and executes headless Chromium journeys covering: registration/login, OIDC + PKCE redirect loop, `/workspaces` & `?invite=`, TOTP enrollment + `/mfa-challenge`, and `/account` session revocation.
3. Optional CI job (or documented marker/script) runs cleanly without breaking unit tests when Chromium binaries are absent, while executing deterministically when Playwright Chromium is installed.
4. All test files remain `<500` lines with zero private mock backdoors.

## Acceptance Criteria

```gherkin
Scenario: Execute headless Chromium Playwright E2E journeys across Portal login, OIDC PKCE loop, workspaces, MFA step-up, and session revocation
  Given a local uvicorn server running the real identity-service backend and Hosted Portal SPA
  When Playwright headless Chromium runs the E2E suite under "tests/e2e/"
  Then users complete registration and login, finish an OIDC S256 PKCE redirect loop, create and switch workspaces and accept an invite link, enroll TOTP and pass "/mfa-challenge", and revoke active sessions from "/account"
```

## Hypothesis Invariant Properties
- Existing Portal URL/redirect and OIDC PKCE invariants remain verified by property tests; browser E2E focuses on deterministic observable DOM/cookie/redirect state transitions.

## Mutation Testing Scope
- E2E browser scripts excluded from `mutmut` (slow browser execution); underlying domain modules remain covered by unit/property mutation scopes.

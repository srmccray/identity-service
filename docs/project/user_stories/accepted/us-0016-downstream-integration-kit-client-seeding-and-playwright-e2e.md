---
id: '0016'
title: "Downstream Integration Kit, Declarative Client Seeding, and Playwright E2E"
status: Accepted
created: 2026-12-19
persona: "Priya"
target_bc: "sdk"
feature: "FEAT-SDK-02"
governing_prd: "PRD-0005"
scenarios:
  - "Manage OIDC clients via admin CRUD APIs and seed clients idempotently with scripts/seed_clients.py"
  - "Build identity-client 0.2.0 and verify the full OIDC, RBAC, and webhook contract via the reference relying-party app"
  - "Execute headless Chromium Playwright E2E journeys across Portal login, OIDC PKCE loop, workspaces, MFA step-up, and session revocation"
---

# US-0016 — Downstream Integration Kit, Declarative Client Seeding, and Playwright E2E

## Governing PRD
- [`PRD-0005: Lambda Container Images, Downstream Integration Kit & Admin Operations Console`](../../product/accepted/prd-0005-container-lambda-integration-kit-and-admin-ops.md)

## User Story

**As** Priya (architecting `movie-ranking` v2 and future sibling FastAPI apps),
**I want** admin OIDC client lifecycle APIs with an idempotent client seeder, a packaged `identity-client` `0.2.0` SDK proven by a standalone reference relying-party app, and headless Chromium Playwright E2E tests against the real Hosted Portal,
**So that** any downstream app can integrate with `auth.stephenmccray.com` confidently even before `movie-ranking` v2 exists.

## Acceptance Criteria

```gherkin
Scenario: Manage OIDC clients via admin CRUD APIs and seed clients idempotently with scripts/seed_clients.py
  Given an authenticated operator with header "X-Admin-Key" and a client manifest JSON containing "movie-ranking"
  When the operator lists, updates, or deletes clients via "/v1/admin/clients" or runs "scripts/seed_clients.py" in "--dry-run" and "--apply" modes
  Then "--dry-run" previews planned creates and updates without mutating state
  And repeated "--apply" runs produce identical client state with audit events recorded and zero duplicate clients

Scenario: Build identity-client 0.2.0 and verify the full OIDC, RBAC, and webhook contract via the reference relying-party app
  Given "packages/identity-client" at version "0.2.0" and "examples/reference-app/"
  When the SDK package is built with "uv build" and the reference app test suite executes
  Then wheel and sdist artifacts build cleanly at version "0.2.0"
  And the reference FastAPI app completes OIDC Authorization Code plus S256 PKCE login, offline JWKS "CurrentPrincipal" verification, "require_permission" enforcement, and signed "user.deleted" webhook verification

Scenario: Execute headless Chromium Playwright E2E journeys across Portal login, OIDC PKCE loop, workspaces, MFA step-up, and session revocation
  Given a local uvicorn server running the real identity-service backend and Hosted Portal SPA
  When Playwright headless Chromium runs the E2E suite under "tests/e2e/"
  Then users complete registration and login, finish an OIDC S256 PKCE redirect loop, create and switch workspaces and accept an invite link, enroll TOTP and pass "/mfa-challenge", and revoke active sessions from "/account"
```

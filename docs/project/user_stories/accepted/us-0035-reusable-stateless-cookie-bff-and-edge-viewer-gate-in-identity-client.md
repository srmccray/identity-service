---
id: '0035'
title: "Reusable Stateless Cookie BFF, Edge Viewer-Gate, and Offline BFF Testing in identity-client"
status: Accepted
created: 2026-12-25
persona: "Priya"
target_bc: "sdk"
feature: "FEAT-SDK-03"
governing_prd: "PRD-0012"
scenarios:
  - "Complete OIDC PKCE login, refresh rotation, silent resume, CSRF protection, and owner allowlist via build_bff_router"
  - "Mint, verify, reload, and rotate HS256 edge viewerGate site cookies without downtime"
  - "Test BFF flows and FastAPI principal overrides offline with LocalIssuer and TestPrincipal"
---

# US-0035 — Reusable Stateless Cookie BFF, Edge Viewer-Gate, and Offline BFF Testing in `identity-client`

## Governing PRD
- [`PRD-0012: Upstream Stateless Cookie BFF & Edge Viewer-Gate SDK in identity-client`](../../product/accepted/prd-0012-upstream-stateless-cookie-bff-and-edge-gate-sdk.md)

## User Story

**As** Priya (and Nina spinning up new FastAPI services),
**I want** `identity-client` `0.4.0` to provide a configurable Stateless Cookie BFF router, `@srmccray/platform-cdk` `viewerGate` site-cookie/key-rotation helpers, and offline OIDC code/refresh + `TestPrincipal` testing primitives,
**So that** new and existing services integrate authentication and edge gating in ~25 lines of configuration with zero duplicated security code.

## Acceptance Criteria

```gherkin
Scenario: Complete OIDC PKCE login, refresh rotation, silent resume, CSRF protection, and owner allowlist via build_bff_router
  Given a FastAPI app mounting "build_bff_router" with "BFFConfig" and an optional "owner_emails" allowlist
  When a user completes "/login" and "/callback", accesses "/me", rotates tokens via "/refresh" or "/resume", and calls "/logout"
  Then HttpOnly access/refresh cookies and a double-submit CSRF cookie are set on valid sessions
  And non-allowlisted users or replayed refresh tokens are rejected with 403/401 and all session cookies cleared

Scenario: Mint, verify, reload, and rotate HS256 edge viewerGate site cookies without downtime
  Given a "SiteKeyRing" configured on "BFFConfig(site_cookie_name='site_session')"
  When a user authenticates and an operator runs "site_key_ops" commands ("init", "sync", "rotate", "retire", "revoke-all")
  Then the BFF mints compact HS256 tokens verifiable against "SiteKeyRing" without leaking identity claims
  And key rotation adds new keys to the edge store before activating them and removes retired keys from the primary store before deleting them from the edge

Scenario: Test BFF flows and FastAPI principal overrides offline with LocalIssuer and TestPrincipal
  Given an offline "LocalIssuer" with "issue_authorization_code" and "mock_transport" plus "TestPrincipal"
  When a test exchanges an authorization code with S256 PKCE, rotates the refresh token, or overrides a route with "create_test_principal_dependency"
  Then all flows complete deterministically with zero network access
  And replaying a consumed refresh token revokes the refresh token family
```

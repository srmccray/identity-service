---
id: '0004'
title: "Hosted Auth & Account Portal (auth.stephenmccray.com) with Multi-App Silent SSO"
status: Accepted
created: 2026-12-17
persona: "Elena"
target_bc: "portal"
feature: "FEAT-PORTAL-01"
governing_prd: "PRD-0001"
scenarios:
  - "Render per-client branding during OIDC PKCE login flow on auth.stephenmccray.com"
  - "Complete silent SSO (prompt=none) into a second registered application without re-prompting"
  - "Manage linked providers, active sessions, and account deletion with double-submit CSRF enforcement"
---

# US-0004 — Hosted Auth & Account Portal (`auth.stephenmccray.com`) with Multi-App Silent SSO

## Governing PRD
- [`PRD-0001: Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration`](../../product/accepted/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md)

## User Story

**As** Elena,
**I want** a clean hosted portal at `auth.stephenmccray.com` that signs me into `movies.stephenmccray.com` and sibling apps with one shared session and lets me manage my security settings in one place,
**So that** I only sign in once and every connected application stays lightweight and consistent.

## Acceptance Criteria

```gherkin
Scenario: Render per-client branding during OIDC PKCE login flow on auth.stephenmccray.com
  Given "movie-ranking-web" is registered with display_name "Movie Ranking" and redirect_uri "https://movies.stephenmccray.com/auth/callback"
  When an unauthenticated user visits "/oauth/authorize" for "movie-ranking-web" with an S256 PKCE challenge
  Then the Hosted Portal renders "Sign in to Movie Ranking"
  And submitting valid credentials redirects to "https://movies.stephenmccray.com/auth/callback" with a single-use "code" and matching "state"
```

```gherkin
Scenario: Complete silent SSO (prompt=none) into a second registered application without re-prompting
  Given Elena already holds an active httpOnly portal session cookie at "auth.stephenmccray.com"
  When a second registered client "watchlist-app" requests GET "/oauth/authorize" with "prompt=none" and S256 PKCE
  Then "/oauth/authorize" immediately redirects back to "watchlist-app" with a valid authorization "code" without prompting for credentials
```

```gherkin
Scenario: Manage linked providers, active sessions, and account deletion with double-submit CSRF enforcement
  Given Elena is signed into the Hosted Account Portal "/account"
  When a browser script sends POST "/v1/users/me/sessions/revoke-others" without a matching "X-CSRF-Token" header
  Then the response status is 403 Forbidden
  When the portal sends the request with the matching "X-CSRF-Token" header
  Then the response status is 200 and all other active refresh sessions are revoked
```

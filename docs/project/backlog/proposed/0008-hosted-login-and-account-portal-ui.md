---
id: '0008'
title: Hosted Login and Account Portal UI (auth.stephenmccray.com) with Per-Client Branding
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0006
  - TASK-0007
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0006
  - ADR-0013
governing_prds:
  - PRD-0001
governing_stories:
  - US-0004
target_bc: portal
---

# TASK-0008: Hosted Login and Account Portal UI (`auth.stephenmccray.com`) with Per-Client Branding

## Summary
Build the lightweight static Hosted Login & Account Portal in `portal/` deployed to S3 + CloudFront at `auth.stephenmccray.com`: OIDC login & registration screens rendering per-client branding (*"Sign in to Movie Ranking"*), Google Sign-In button, forgot/reset password flow, and `/account` self-service portal (set/change password, link/unlink Google, inspect & revoke active sessions, delete account) using `httpOnly` session cookies + double-submit `X-CSRF-Token` and generated OpenAPI TypeScript types.

## Definition of Done (Blackbox Frontdoor TDD)
1. Portal routes (`/login`, `/register`, `/forgot-password`, `/reset-password`, `/account`) consume OpenAPI-generated types and send `X-CSRF-Token` on all mutating cookie-authenticated requests.
2. OIDC authorize transactions display registered client branding and redirect cleanly back to `movies.stephenmccray.com` (and sibling apps) upon sign-in or registration.
3. Account settings UI allows Google-born users to set a password, link/unlink Google, revoke other sessions, and delete their account with confirmation.
4. Verified via automated component/E2E tests with zero `localStorage` token persistence and all files `<500` lines.

## Acceptance Criteria

```gherkin
Scenario: Complete branded OIDC login and manage account methods in Hosted Portal
  Given an OIDC login request from "movie-ranking-web"
  When the user signs in on the Hosted Portal
  Then client branding is rendered and the browser redirects back with an authorization code and zero tokens in localStorage
```

## Hypothesis Invariant Properties
- Randomized redirect query parameters and untrusted error codes render safely with zero open-redirect or XSS injection vectors.

## Mutation Testing Scope
- Portal API client CSRF/redirect helpers and state transitions.

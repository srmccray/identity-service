---
id: '0006'
title: Registered OIDC Clients, S256 PKCE Authorization Flow, Rotating Refresh Families, and Portal Session Cookies
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0003
  - TASK-0005
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0006
  - ADR-0013
  - ADR-0014
  - ADR-0015
governing_prds:
  - PRD-0001
governing_stories:
  - US-0002
  - US-0004
target_bc: authn
---

# TASK-0006: Registered OIDC Clients, S256 PKCE Authorization Flow, Rotating Refresh Families, and Portal Session Cookies

## Summary
Implement the OAuth 2.1 / OIDC Authorization Server in `src/authn/`: registered OIDC client store (`client_id` e.g. `movie-ranking-web`, exact `redirect_uris`, `display_name`/branding), `GET /oauth/authorize` (supporting `code_challenge_method=S256` and silent SSO `prompt=none`), `POST /oauth/token` (`authorization_code` + `refresh_token` grants), Postgres-persisted single-use rotating refresh-token session families with replay family revocation, active session listing/revocation (`/v1/users/me/sessions`), and central `httpOnly` portal session + double-submit `X-CSRF-Token` cookies.

## Definition of Done (Blackbox Frontdoor TDD)
1. Unregistered `client_id` or non-exact `redirect_uri` is rejected before redirecting; `plain` or missing PKCE is rejected for public clients.
2. Authorization codes are Postgres-backed, single-use, short-lived, and verify `BASE64URL(SHA256(code_verifier)) == code_challenge`.
3. Refresh tokens rotate on every `grant_type=refresh_token` exchange; replaying a consumed refresh token returns `401 Unauthorized` and revokes the entire session family.
4. Portal cookie session enforces `X-CSRF-Token` on unsafe HTTP methods (`403 Forbidden` when missing/mismatched) and enables `prompt=none` silent SSO across sibling registered clients.
5. Verified via `pytest-bdd` scenarios for `US-0002` & `US-0004` and Hypothesis PKCE/session-family state-machine tests (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Enforce S256 PKCE and revoke refresh session family on token replay
  Given an OIDC client exchanges a valid authorization code and PKCE verifier for refresh token "RT-1"
  When "RT-1" is rotated to "RT-2" and "RT-1" is subsequently replayed
  Then HTTP 401 is returned and "RT-2" is immediately invalidated
```

## Hypothesis Invariant Properties
- `@given(...)`: S256 PKCE verifiers match exclusively their RFC 7636 challenge, and refresh-token family state machines revoke 100% of descendant tokens upon any ancestor replay.

## Mutation Testing Scope
- `src/authn/` PKCE verifier, authorization-code lifecycle, and refresh-session family aggregate (`>=80%` mutant kill target).

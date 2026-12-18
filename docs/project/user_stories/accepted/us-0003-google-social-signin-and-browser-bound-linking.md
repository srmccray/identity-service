---
id: '0003'
title: "Google Social Sign-In and Browser-Bound Account Linking and Unlinking"
status: Accepted
created: 2026-12-17
persona: "Elena"
target_bc: "authn"
feature: "FEAT-AUTHN-02"
governing_prd: "PRD-0001"
scenarios:
  - "Sign in or auto-provision account via verified Google OIDC callback without URL tokens"
  - "Bind explicit Google account linking to the initiating browser session"
  - "Prevent unlinking Google when it is the user's sole active login factor"
---

# US-0003 — Google Social Sign-In and Browser-Bound Account Linking and Unlinking

## Governing PRD
- [`PRD-0001: Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration`](../../product/accepted/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md)

## User Story

**As** Elena,
**I want** to sign in with Google and safely link or unlink my Google identity from my account portal without risking account-linking hijacks or locking myself out,
**So that** I can switch freely between Google Sign-In and password authentication.

## Acceptance Criteria

```gherkin
Scenario: Sign in or auto-provision account via verified Google OIDC callback without URL tokens
  Given a valid Postgres-persisted Google OAuth state nonce
  When Google redirects to GET "/v1/auth/google/callback" with a valid code and verified email claim
  Then the response sets the httpOnly portal session cookie and readable csrf_token cookie
  And the redirect Location URL contains zero JWT or refresh token query parameters
```

```gherkin
Scenario: Bind explicit Google account linking to the initiating browser session
  Given authenticated user "Elena" initiates GET "/v1/auth/google/link"
  When a different browser session completes GET "/v1/auth/google/callback" with that link state
  Then the link is rejected with a "session_mismatch" error and zero identity mutation occurs
```

```gherkin
Scenario: Prevent unlinking Google when it is the user's sole active login factor
  Given an authenticated Google-only user with "has_password": false
  When the user sends DELETE "/v1/users/me/identities/google" with a valid X-CSRF-Token
  Then the response status is 409 Conflict
  When the user first sets a password and repeats DELETE "/v1/users/me/identities/google"
  Then the response status is 204 and GET "/v1/users/me" lists zero linked Google identities
```

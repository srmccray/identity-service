---
id: '0031'
title: "Per-Client Allowed Auth Methods and OIDC idp_hint=google Routing"
status: Accepted
created: 2026-12-21
persona: "Sam"
target_bc: "authn"
feature: "FEAT-AUTHN-31"
governing_prd: "PRD-0001"
scenarios:
  - "OIDC client policy restricts movie-ranking-web to Google auth and preserves Silent SSO"
  - "GET /oauth/authorize with idp_hint=google routes directly to Google OAuth and hides password/passkey login"
---

# US-0031 — Per-Client Allowed Auth Methods and OIDC idp_hint=google Routing

## Governing PRD
- [`PRD-0001: Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration`](../../product/shipped/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md)

## User Story

**As a** Sam,
**I want** OIDC clients to declare `allowed_auth_methods` (such as `["google"]` for `movie-ranking-web`) and `/oauth/authorize` to honor `idp_hint=google` while preserving Silent SSO for Google-authenticated sessions,
**So that** Google-only downstream apps never expose username/password or passkey prompts and enforce the policy both in the Hosted Portal UI and server-side.

## Acceptance Criteria

```gherkin
Scenario: OIDC client policy restricts movie-ranking-web to Google auth and preserves Silent SSO
  Given movie-ranking-web is configured with allowed_auth_methods: ["google"]
  When an authenticated Google portal session hits GET /oauth/authorize
  Then Silent SSO issues an authorization code without re-prompting, whereas a password-only portal session or POST /v1/auth/login with client_id=movie-ranking-web is rejected
```

```gherkin
Scenario: GET /oauth/authorize with idp_hint=google routes directly to Google OAuth and hides password/passkey login
  Given an unauthenticated browser requests GET /oauth/authorize with idp_hint=google
  When Google OAuth is configured
  Then /oauth/authorize redirects directly to Google OAuth (or renders the Google-only portal view on /login when error=access_denied is returned)
```

---
id: '0075'
title: "Per-client allowed_auth_methods and OIDC idp_hint=google routing"
status: Complete
created: 2026-12-21
persona: Sam
target_bc: authn
dependencies:
  - TASK-0006
  - TASK-0007
  - TASK-0008
governing_adrs:
  - ADR-0013
governing_prds:
  - PRD-0001
governing_stories:
  - US-0031
---

# TASK-0075: Per-client allowed_auth_methods and OIDC idp_hint=google routing

## Summary
Add declarative `allowed_auth_methods` (default `["password", "google", "passkey"]`) to `OAuthClientModel` + Alembic `0009_client_allowed_auth_methods.py`, enforce it server-side on `/v1/auth/login`, passkey auth, and `/oauth/authorize` Silent SSO `amr` checks, support `idp_hint=google` direct Google OAuth redirect & Google-only portal fallback, and seed `config/clients.movie-ranking.json` with `allowed_auth_methods: ["google"]` and `logo_url: "https://movies.stephenmccray.com/logo-mark.png"`.

## Definition of Done
1. `allowed_auth_methods` persists on `oauth_clients`, validates non-empty subsets of `("password", "google", "passkey")`, and is exposed via `/v1/oidc/clients/{client_id}` and `seed_clients.py`.
2. `/oauth/authorize` honors `idp_hint=google` and `allowed_auth_methods` (preserving Google Silent SSO, rejecting non-allowed methods).
3. Portal UI hides password/passkey forms when `allowed_auth_methods` excludes them or `idp_hint=google` is set, and all Python + Node + SpecOps checks pass cleanly.

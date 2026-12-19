---
title: "Authentication, Sessions & Federation Technical Reference"
bounded_context: "authn"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0001"
governing_story: "US-0002"
---

# Authentication, Sessions & Federation Technical Reference (`authn`)

Authoritative public HTTP frontdoor reference for OIDC discovery, Ed25519 JWKS, PKCE flows, rotating refresh-token session families, central `httpOnly` portal cookies, and Google social sign-in/linking.

## Discovery & Keys
- `GET /.well-known/openid-configuration` — RFC 8414 / OIDC Discovery metadata (`Cache-Control: public, max-age=300, stale-while-revalidate=3600`).
- `GET /.well-known/jwks.json` — Active and retiring `OKP` (`Ed25519`) public keys for `EdDSA` verification (`d` never exposed).

## OAuth 2.1 / OIDC Endpoints
- `POST /v1/admin/clients` — Register an OIDC client (`client_id`, `display_name`, exact `redirect_uris`, `allowed_scopes`, `logo_url`, `accent_color`). Requires `X-Admin-Key`.
- `GET /v1/oidc/clients/{client_id}` — Public client branding metadata for the Hosted Portal.
- `GET /oauth/authorize` — Validates `S256` PKCE (`code_challenge_method=S256`) and exact `redirect_uri`. Supports `prompt=none` silent SSO when a `portal_session` cookie is active; otherwise redirects to `/login?...`.
- `POST /oauth/token` — Exchanges `grant_type=authorization_code` (with `code_verifier`) or `grant_type=refresh_token` (single-use rotation; replaying a consumed refresh token returns `401` and revokes the entire session family).
- `GET /oauth/userinfo` — Returns `sub`, `email`, `email_verified`, and `has_password` for an authenticated principal.

## Portal Sessions & Google Social Auth
- `POST /v1/auth/login` — Authenticates email/password (including transparent `bcrypt` -> Argon2id upgrade), sets `httpOnly` `portal_session` + readable `csrf_token` cookies, and returns `EdDSA` tokens.
- `POST /v1/auth/logout` — Revokes active `portal_session` and expires cookies (`204`).
- `GET /v1/users/me/sessions`, `DELETE /v1/users/me/sessions/{session_id}`, `POST /v1/users/me/sessions/revoke-others` — List and revoke active sessions (double-submit `X-CSRF-Token` required on cookie-authenticated mutations).
- `GET /v1/auth/google/login`, `GET /v1/auth/google/link`, `GET /v1/auth/google/callback`, `DELETE /v1/users/me/identities/{provider}` — Postgres-persisted OAuth state, verified-email enforcement, browser-session-bound linking (`session_mismatch` guard), and sole-factor unlink protection (`409`).

## Specifications & Traceability
- **Governing PRD**: [PRD-0001](../../project/product/accepted/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md)
- **User Stories**: [US-0002](../../project/user_stories/accepted/us-0002-eddsa-jwks-oidc-pkce-and-rotating-refresh-sessions.md), [US-0003](../../project/user_stories/accepted/us-0003-google-social-signin-and-browser-bound-linking.md)

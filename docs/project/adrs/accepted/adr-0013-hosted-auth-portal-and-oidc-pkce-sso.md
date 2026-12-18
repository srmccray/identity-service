# ADR-0013: Hosted Auth & Account Portal (`auth.stephenmccray.com`) with OIDC + PKCE Multi-App SSO

## Status
Accepted

## Context
In `movie-ranking` v1, authentication UI (`/login`, `/register`, Google OAuth callbacks, and account linking in `/settings`) and OAuth state tables lived directly inside the application. Repeating custom login screens, social callbacks, password-reset UIs, and future Passkey/MFA ceremonies across `movie-ranking` v2 and subsequent applications duplicates security-critical code and prevents seamless Single Sign-On (SSO) across `*.stephenmccray.com`.

## Decision
We adopt a **Hosted Login & Account Portal (`auth.stephenmccray.com`) backed by OAuth 2.1 / OpenID Connect (Authorization Code + PKCE)**:
1. `identity-service` hosts the central sign-in, registration, Google social login, password recovery, linked-account management, and active-session portal UI (`portal/`), served statically via S3 + CloudFront at `auth.stephenmccray.com`.
2. Downstream applications (starting with `movie-ranking` v2 at `movies.stephenmccray.com`) register as OIDC clients (`client_id`, allowed `redirect_uris`, branding metadata) and delegate interactive login/account management via OIDC Authorization Code + S256 PKCE redirects—requiring zero app-embedded auth pages or credential endpoints.
3. The portal maintains an `httpOnly`, `Secure`, `SameSite=Lax` central session cookie scoped to `auth.stephenmccray.com` with double-submit CSRF protection (`X-CSRF-Token`), enabling silent multi-app SSO (`prompt=none`) across registered applications while keeping raw credentials and refresh tokens off downstream origins.
4. All underlying OIDC (`/oauth/*`, `/.well-known/*`) and REST (`/v1/*`) endpoints remain public frontdoors for automated blackbox verification, CLIs, and machine clients.

## Consequences
- **Positive**: Eliminates ~600+ lines of auth/OAuth code and auth UI from `movie-ranking` v2; delivers automatic multi-app SSO; allows Milestone 2 Passkeys and MFA to roll out across all apps with zero downstream frontend changes.
- **Negative**: `identity-service` owns a lightweight frontend (`portal/`) alongside its FastAPI backend and must support basic per-client display branding (app name, logo URL, return link).

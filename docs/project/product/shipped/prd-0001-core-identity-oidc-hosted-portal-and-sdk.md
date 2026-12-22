---
id: '0001'
title: Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration
status: Shipped
shipped_date: 2026-12-18
created: 2026-12-17
target_persona: Elena, Priya, Devon
component: core
---

# PRD-0001 — Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration

## Who this is for

- **Elena (Consumer & Multi-App User)**: Signs into `movies.stephenmccray.com` (`movie-ranking` v2) and sibling apps through one central session at `auth.stephenmccray.com` using email/password or Google, sets/resets passwords, manages linked accounts and sessions, and retains her migrated `movie-ranking` v1 account seamlessly.
- **Priya (Downstream App Architect)**: Rebuilds `movie-ranking` v2 with zero app-embedded login/register UI, zero `oauth_state` or password tables, zero per-request `SELECT * FROM users` database hits via the `identity-client` offline JWKS FastAPI SDK, and deterministic cascade cleanup via signed `user.deleted` webhooks.
- **Devon (Serverless Platform & Security Operator)**: Deploys `auth.stephenmccray.com` on near-$0/month AWS serverless infrastructure (CloudFront, S3 OAC, HTTP API, ARM64 Python 3.13 Lambda, PostgreSQL, SSM) with edge-cached JWKS and a hash-chained security audit trail.

## What the person cannot do today

- `movie-ranking` v1 embeds ~600+ lines of custom password/Google OAuth routers, `oauth_state` persistence, and React login/register/linking pages inside the app, signs 24-hour symmetric `HS256` tokens via unmaintained `python-jose` with no server-side revocation, and executes a PostgreSQL user query on every API call.
- Users who created an account via Google Sign-In in `movie-ranking` v1 have `hashed_password = None` and cannot set a password, reset a forgotten password, unlink a provider, inspect active sessions, or delete their account across services.
- Multiple `*.stephenmccray.com` applications cannot share a single sign-on session without duplicating credential handling and secrets.

## What good looks like

1. **Global User Identity, Argon2id + Bcrypt Migration & Complete Password Lifecycle (`identity`)**:
   - Global user registration, profile retrieval (`/v1/users/me` returning `linked_identities`, `has_password`, `email_verified`), Argon2id hashing (`argon2-cffi`), transparent verification and on-login upgrade of imported `movie-ranking` v1 `$2b$` `bcrypt` hashes, set/change/forgot-password flows, account deletion, and an admin migration import endpoint preserving original `UUID` (`sub`) identifiers.
2. **EdDSA JWKS, Rotating Refresh Sessions & OIDC + S256 PKCE Provider (`authn`)**:
   - Asymmetric `Ed25519` (`EdDSA`) token signing (`PyJWT` + `cryptography`) with `kid` key rotation (`/.well-known/jwks.json`), RFC 8414 OIDC Discovery (`/.well-known/openid-configuration`), registered OAuth2 client applications (`aud`, redirect URI allowlists, display branding), Authorization Code + S256 PKCE + silent SSO (`prompt=none`), and Postgres-backed single-use rotating refresh-token session families with replay revocation.
3. **Google OAuth Social Login & Browser-Bound Account Linking (`authn`)**:
   - First-class Google OIDC login, verified-email linking policy, and authenticated link/unlink workflows bound to the initiating browser session (`httpOnly` portal session cookie + double-submit `X-CSRF-Token`) preventing CSRF account-linking attacks.
4. **Hosted Login & Account Portal at `auth.stephenmccray.com` (`portal`)**:
   - Lightweight static web portal (`/login`, `/register`, `/forgot-password`, `/reset-password`, `/account`) rendering client branding (e.g., *"Sign in to Movie Ranking"*), managing linked Google/password methods, revoking active sessions, and driving OIDC PKCE redirects.
5. **FastAPI Resource-Server SDK & Signed Lifecycle Webhooks (`sdk`, `audit`)**:
   - Installable `identity-client` Python workspace package providing `CurrentPrincipal` (stateless cached-JWKS `EdDSA` verification + optional cookie/CSRF extraction) and `verify_webhook_signature` for `HMAC-SHA256`-signed `user.deleted` / `user.updated` outbox webhooks, backed by an append-only hash-chained security audit store.
6. **Serverless AWS CDK Stack & Offline OpenAPI Contract (`infra`, `core`)**:
   - AWS CDK stack deploying S3 + OAC (`portal/`), CloudFront edge-caching `/.well-known/*`, API Gateway HTTP API route throttling, ARM64 Python 3.13 Lambda (`FastAPI + Mangum`, `NullPool` Postgres, SSM `SecureString` secrets, `X-Request-ID` JSON logs), and deterministic offline `openapi.json` export.

## What this does not do

- Does not force consumer users to create or join a tenant/organization before signing into `movie-ranking` v2 (shared workspaces/groups and RBAC are delivered in `PRD-0002`).
- Does not require Passkeys, TOTP MFA, M2M API keys, or enterprise SAML/OIDC federation in Milestone 1 (deferred to `PRD-0002` and inherited transparently via the Hosted Portal).
- Does not store application-domain data such as movies, ratings, watch history, or TMDB metadata.

## Checkable Outcomes

1. Registering via `POST /v1/users` returns HTTP `201 Created` with a canonical `UUID` and never exposes password hashes; importing a `movie-ranking` v1 user with a `$2b$` bcrypt hash and original `UUID` via `POST /v1/admin/migrations/users` allows `POST /v1/auth/login` with the existing password (`200 OK`, preserving `sub == UUID`) and upgrades the stored hash to Argon2id.
2. Authenticated `GET /v1/users/me` returns HTTP `200 OK` with `id`, `email`, `email_verified`, `has_password`, and `linked_identities`; a Google-only user (`has_password: false`) calling `POST /v1/users/me/password` sets a password (`200 OK`) and subsequent password login succeeds, while `POST /v1/auth/password-reset/confirm` with an expired or replayed token returns HTTP `400 Bad Request`.
3. `GET /.well-known/openid-configuration` and `GET /.well-known/jwks.json` return HTTP `200 OK` with `Cache-Control` edge-caching headers and public `Ed25519` JWKS keys; exchanging an Authorization Code at `POST /oauth/token` succeeds with HTTP `200 OK` only when `code_verifier` matches the `S256` `code_challenge` and returns HTTP `400 Bad Request` otherwise.
4. Rotating a refresh token via `POST /oauth/token` (`grant_type=refresh_token`) issues a new `EdDSA` access token and single-use refresh token (`200 OK`); replaying the consumed refresh token returns HTTP `401 Unauthorized` and immediately revokes all tokens in that session family.
5. Completing Google OAuth callback creates or authenticates the user only when `email_verified` is `true`, sets `httpOnly` session and `csrf_token` cookies without placing tokens in redirect URLs, rejects link callbacks lacking matching browser session ownership, and blocks unlinking Google via `DELETE /v1/users/me/identities/google` with HTTP `409 Conflict` if the user has no other active login method (`has_password == false`).
6. Navigating to the Hosted Portal (`portal/`) with registered client parameters (`client_id=movie-ranking-web`, `code_challenge`, `redirect_uri`) renders client branding, enforces `X-CSRF-Token` on unsafe cookie-authenticated requests (`403 Forbidden` when missing), supports silent SSO (`prompt=none`) across a second registered client without re-entering credentials, and redirects back with an authorization `code`.
7. Verifying an `EdDSA` bearer token through `identity_client` (`CurrentPrincipal`) in a downstream FastAPI test app succeeds offline against cached JWKS keys with zero database queries and rejects expired, wrong-`aud`, or tampered tokens with HTTP `401 Unauthorized`.
8. Deleting an account via `DELETE /v1/users/me` revokes active sessions, records a hash-chained audit entry verifiable via `GET /v1/audit-events/verify`, and emits an `HMAC-SHA256`-signed `user.deleted` webhook payload accepted by `identity_client.verify_webhook_signature` and rejected on signature mismatch.

## Linked User Stories

- [US-0001: Global User Registration, Password Lifecycle, and Legacy Bcrypt Migration](../../user_stories/accepted/us-0001-global-user-registration-password-lifecycle-and-migration.md)
- [US-0002: EdDSA JWKS Discovery, OIDC S256 PKCE Exchange, and Rotating Refresh Session Families](../../user_stories/accepted/us-0002-eddsa-jwks-oidc-pkce-and-rotating-refresh-sessions.md)
- [US-0003: Google Social Sign-In and Browser-Bound Account Linking and Unlinking](../../user_stories/accepted/us-0003-google-social-signin-and-browser-bound-linking.md)
- [US-0004: Hosted Auth & Account Portal (`auth.stephenmccray.com`) with Multi-App Silent SSO](../../user_stories/accepted/us-0004-hosted-auth-portal-and-multi-app-silent-sso.md)
- [US-0005: Zero-DB Offline JWKS Token and Webhook Verification via `identity-client` FastAPI SDK](../../user_stories/accepted/us-0005-zero-db-jwks-and-webhook-verification-fastapi-sdk.md)
- [US-0006: Hash-Chained Security Audit Trail, Webhook Outbox, and Serverless CDK Deployment](../../user_stories/accepted/us-0006-hash-chained-audit-webhook-outbox-and-serverless-cdk.md)
- [US-0031: Per-Client Allowed Auth Methods and OIDC idp_hint=google Routing](../../user_stories/accepted/us-0031-per-client-allowed-auth-methods-and-idp-hint.md)

## Implementing Backlog Tasks

- `TASK-0001`: Serverless Hexagonal Foundation, Async Postgres, SSM Config, and Offline OpenAPI Export (`core`)
- `TASK-0002`: Hash-Chained Security Audit Store and Transactional Webhook Outbox (`audit`)
- `TASK-0003`: Global User Registration, Argon2id + Bcrypt Upgrade, and Movie-Ranking v1 Migration API (`identity`)
- `TASK-0004`: Password Lifecycle (Set, Change, Single-Use Reset) and Account Deletion Webhooks (`identity`)
- `TASK-0005`: Ed25519 (EdDSA) Signing Keyring, Edge-Cached JWKS, and OIDC Discovery Metadata (`authn`)
- `TASK-0006`: Registered OIDC Clients, S256 PKCE Authorization Flow, Rotating Refresh Families, and Portal Session Cookies (`authn`)
- `TASK-0007`: Google OIDC Social Sign-In and Browser-Bound Account Linking and Safe Unlinking (`authn`)
- `TASK-0008`: Hosted Login and Account Portal UI (`auth.stephenmccray.com`) with Per-Client Branding (`portal`)
- `TASK-0009`: `identity-client` FastAPI SDK (Zero-DB Cached JWKS Verifier and Signed Webhook Verifier) (`sdk`)
- `TASK-0010`: AWS CDK Serverless Stack (`auth.stephenmccray.com`, Edge-Cached JWKS, S3 Portal, and Mangum Lambda) (`infra`)
- `TASK-0075`: Per-client `allowed_auth_methods` and OIDC `idp_hint=google` routing (`authn`)

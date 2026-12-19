# Delivery Roadmap

## Milestone 1: Core Identity, Hosted OIDC Portal (`auth.stephenmccray.com`) & `movie-ranking` v2 Launch (`PRD-0001`)
Deliver everything required to run `auth.stephenmccray.com` on AWS serverless infrastructure and launch `movie-ranking` v2 with zero embedded auth pages or per-request user DB lookups:
- **Hexagonal Foundation & Audit Outbox (`core`, `audit`)**: Async SQLAlchemy 2.0 (`asyncpg` + Lambda `NullPool`) + Alembic migrations, RFC 7807 Problem Details, `X-Request-ID` JSON logs, offline OpenAPI export, hash-chained security audit log, and transactional webhook outbox.
- **Global User Identity & Migration (`identity`)**: Email/password registration (Argon2id), transparent legacy `bcrypt` verification & on-login upgrade to Argon2id, password set/change/reset flows, `/v1/users/me` profile, admin bulk-import API preserving `movie-ranking` v1 `UUID`s, and signed `user.deleted` / `user.updated` webhooks.
- **EdDSA JWKS, OIDC + PKCE & Google Social Linking (`authn`)**: `Ed25519` asymmetric signing with `kid` rotation (`/.well-known/jwks.json`), single-use rotating refresh-token session families, OIDC discovery (`/.well-known/openid-configuration`), Authorization Code + S256 PKCE + silent SSO (`prompt=none`), and Google OAuth login + browser-bound account link/unlink.
- **Hosted Login & Account Portal (`portal`)**: S3/CloudFront web UI at `auth.stephenmccray.com` (`/login`, `/register`, `/forgot-password`, `/reset-password`, `/account`) with per-client app branding (*"Sign in to Movie Ranking"*).
- **Downstream FastAPI SDK & AWS CDK Stack (`sdk`, `infra`)**: Installable `identity-client` Python package (`CurrentPrincipal` offline JWKS verifier + webhook signature verifier) and AWS CDK serverless stack (CloudFront + S3 OAC + edge-cached `/.well-known/*` + HTTP API + ARM64 Python 3.13 Lambda + SSM SecureString).

## Milestone 2: Shared Workspaces/Groups, RBAC, Passkeys/MFA & M2M Credentials (`PRD-0002`)
Expand `auth.stephenmccray.com` with collaborative workspaces and step-up authentication—automatically inherited by `movie-ranking` v2 and future apps:
- **Optional Workspaces & Memberships (`tenants`)**: Create/manage shared workspaces/groups (e.g., Household Watchlist, Movie Club, B2B Org), member invitations, and workspace context switching without forcing org creation on personal users.
- **Workspace & App RBAC (`authz`)**: Built-in (`owner`, `admin`, `editor`, `viewer`) and custom `resource:action` roles, token role/permission claims, and `/v1/authz/evaluate` policy checks.
- **WebAuthn Passkeys & TOTP MFA (`authn`, `portal`)**: Passkey registration/sign-in and TOTP MFA step-up inside the Hosted Portal with `amr` claim propagation.
- **M2M Service Accounts & Upstream Enterprise OIDC (`authn`)**: OAuth2 Client Credentials + rotatable scoped API keys and generic upstream OIDC federation.

- Milestone completion date: 2026-12-18 (Horizon closed for PRD-0001 — Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration — Complete with 100% delivery).

# User Personas

Archetypes representing the end users, downstream application builders, group organizers, and platform operators of **identity-service** (`auth.stephenmccray.com`).

---

## 1. Elena — The Consumer & Multi-App User
- **Role**: End user signing into `movies.stephenmccray.com` (`movie-ranking` v2) and sibling `*.stephenmccray.com` applications.
- **Pain Points**:
  - Separate accounts across sibling apps, inability to set or reset a password when an account started via Google Sign-In, and no visibility into linked logins, active sessions, or full account deletion.
- **Goals with this platform**:
  - Frictionless single sign-on at `auth.stephenmccray.com` via email/password, Google Sign-In, or Passkeys/MFA—with zero forced organization creation.
  - Existing `movie-ranking` v1 credentials and rankings work seamlessly on day one without a forced password reset.
  - Self-service Account Portal (`auth.stephenmccray.com/account`) to link/unlink Google, set/change/reset passwords, revoke active device sessions, and delete her account cleanly across connected apps.

---

## 2. Priya — The Downstream App Architect (`movie-ranking` v2 Builder)
- **Role**: Fullstack engineer building `movie-ranking` v2 and future applications on FastAPI + React + AWS Lambda.
- **Pain Points**:
  - Maintaining 600+ lines of custom auth routers, `oauth_state` tables, Google callbacks, and login/register pages inside every application.
  - Per-request `SELECT * FROM users` database hits on Lambda (`NullPool`), shared symmetric `HS256` secrets, and losing `ON DELETE CASCADE` when `users` moves out of the app database.
- **Goals with this platform**:
  - Zero auth pages or credential tables inside `movie-ranking` v2—delegate login via OIDC Authorization Code + S256 PKCE to `auth.stephenmccray.com`.
  - Drop-in `identity-client` FastAPI SDK (`CurrentPrincipal`) that verifies `EdDSA` JWTs offline via CloudFront-cached `/.well-known/jwks.json` and verifies signed `user.deleted` lifecycle webhooks.

---

## 3. Marcus — The Workspace & Group Organizer
- **Role**: Household lead, Movie Club creator, or B2B organization admin managing a shared workspace.
- **Pain Points**:
  - Single-user silos where families or friend groups cannot share collaborative watchlists or manage member permissions (`owner`, `editor`, `viewer`).
- **Goals with this platform**:
  - Create optional shared workspaces/groups without impacting personal accounts, invite members by email/link, and enforce least-privilege RBAC permissions.

---

## 4. Devon — The Serverless Platform & Security Operator
- **Role**: Platform & Security Engineer operating `auth.stephenmccray.com` on AWS (CloudFront, S3, HTTP API, ARM64 Lambda, PostgreSQL, SSM).
- **Pain Points**:
  - Idle server costs, in-memory session bugs across ephemeral Lambda instances, unrotated signing keys, and opaque credential events.
- **Goals with this platform**:
  - Near-$0/month serverless AWS CDK stack with edge-cached JWKS, 100% Postgres-backed auth state, overlapping `kid` key rotation via SSM Parameter Store, and a tamper-evident hash-chained security audit trail.

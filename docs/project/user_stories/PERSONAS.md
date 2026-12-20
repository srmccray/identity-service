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

---

## 5. Sam — The Supply-Chain & Dependency Security Steward
- **Role**: Security-minded maintainer responsible for package provenance, cryptographic pinning, vulnerability triage, and periodic human-reviewed dependency upgrades across Python, Node/CDK, Docker, and GitHub Actions.
- **Pain Points**:
  - Floating `latest`/`^`/`>=` installs (`npm install --no-package-lock`, unpinned `uvx`, mutable Action tags, unpinned Docker tags) that expose CI and builds to compromised upstream releases.
  - Automated bot PRs opening unvetted version upgrades before release cooldown windows (such as Dependabot proposing a jump to `lambda/python:3.15`).
  - Dev, lint, and CI security tooling bypassing lockfiles and vulnerability scans (`pip-audit --no-dev`).
- **Goals with this platform**:
  - Every dependency, build tool, GitHub Action, and container image is cryptographically locked with verified checksums and immutable digests.
  - Automated version-bump PRs are disabled in favor of scheduled read-only audit reports and periodic human-reviewed updates enforcing a `>= 7 day` release-age cooldown.

---

## 6. Theo — The Identity-Service Core Contributor
- **Role**: Engineer (or reviewer) changing `identity-service` itself and iterating many times per hour.
- **Pain Points**:
  - Every `--reload` regenerates the ephemeral signing key, invalidating tokens, sessions, and downstream JWKS caches.
  - No seed data, invisible password-reset/invite emails, no Postgres parity, and Google flows that need real credentials and internet.
- **Goals with this platform**:
  - One command to a running, seeded, hot-reloading sandbox with stable keys that survive restarts.
  - Visible mailbox, automatic webhook delivery, mock upstream IdP, and local PostgreSQL 16 parity by default with zero cloud dependency.

---

## 7. Nina — The New-System Prototyper
- **Role**: Engineer building a brand-new app or service against identity before it is registered in production.
- **Pain Points**:
  - Cannot test auth without a running identity server or a production-looking issuer; hand-registers clients and users; no way to receive webhooks on `localhost`.
  - Unclear path from "works on my laptop" to staging and production client registration.
- **Goals with this platform**:
  - Local issuer with seeded users/workspaces, test tokens (user, workspace, M2M), impersonation login, and webhooks delivered to `localhost`.
  - Offline `identity_client.testing` fixtures for fast unit tests, and one client manifest that is promoted unchanged to staging and production.

---

## 8. Atlas — The Autonomous Coding Agent in Worktrees
- **Role**: SpecOps worker agent implementing tasks in isolated git worktrees (`.worktrees/<task-id>`), often several in parallel.
- **Pain Points**:
  - Parallel worktrees collide on port `8000` and the local database; interactive setup steps stall non-interactive runs.
  - No machine-readable way to know whether the local stack is healthy or what credentials/URLs it exposes.
- **Goals with this platform**:
  - One non-interactive command with per-worktree port/DB isolation, deterministic seeds, stable exit codes, and `--json` `doctor` output.

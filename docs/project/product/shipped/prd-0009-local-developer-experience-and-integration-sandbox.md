---
id: '0009'
title: Local Developer Experience & Integration Sandbox
status: Shipped
created: 2026-12-20
shipped_date: 2026-12-20
target_persona: Theo, Nina, Atlas, Devon
component: devkit
---

# PRD-0009 — Local Developer Experience & Integration Sandbox

## Who this is for

- **Theo (Core Contributor)**: Wants a fast inner loop on `identity-service` with hot reload that never loses sessions.
- **Nina (New-System Prototyper)**: Wants to build and test a new system against a local identity provider before integrating with production services.
- **Atlas (Autonomous Coding Agent)**: Wants a non-interactive, collision-free sandbox per git worktree.
- **Devon (Platform & Security Operator)**: Wants hard proof that developer conveniences can never be reached in production.
- **Priya (Downstream App Architect)** also benefits from the offline SDK testing kit.

## What the person cannot do today

- Local startup is three manual commands (`alembic upgrade head`, `uvicorn ... --reload`) with an empty `.env.local`, `admin_api_key` unset, and no seed data.
- `issuer` defaults to `https://auth.stephenmccray.com`, so local tokens claim the production issuer.
- `ed25519_signing_keys_json` is empty, so `Ed25519Keyring.from_settings` generates a new ephemeral key on every start; each `--reload` invalidates tokens, sessions, and downstream JWKS caches.
- Password-reset and invitation emails go to an in-memory sender and cannot be seen.
- The webhook outbox is only dispatched by a manual admin call; there is no auto-delivery to a downstream app on `localhost`.
- Google OAuth endpoints are hardcoded in `src/authn/google_helpers.py`, so social/federation flows need real credentials and internet.
- Local SQLite diverges from production PostgreSQL; there is no compose file and `neon.ts` branching is undocumented for development.
- `identity-client` `0.2.0` has no offline test issuer, so a new system cannot unit-test auth without a running server.
- Parallel worktrees/agents collide on port `8000` and the database file.

## What good looks like

### P0 — Safe, Stable, One-Command Sandbox (`US-0030`, `US-0026`)
1. **Environment profile & production safety guard**: `app_env` defaults to `"local"` locally while `Dockerfile` (`ENV APP_ENV=production`), CDK `ApiFunction` environment (`APP_ENV`), and offline OpenAPI export (`build_offline_app(app_env="production")`) explicitly pin non-local profiles. A fail-closed startup guard refuses to boot if `app_env == "local"` while `AWS_LAMBDA_FUNCTION_NAME`, `AWS_EXECUTION_ENV`, or a non-empty `ssm_parameter_prefix` is set; `/_dev/*` is never mounted when `app_env != "local"` (`ADR-0022`).
2. **`scripts/dev.py up` (local Postgres 16 default)**: defaults to `--db postgres` against a 100% local digest-pinned PostgreSQL 16 container (`compose.dev.yml`, `127.0.0.1` binding, per-worktree `identity_dev_<worktree_slug>` database) with `--db sqlite` fallback, persistent dev keyring, local issuer (`http://localhost:<port>`), generated admin key, free HTTP port selection, migrations, and `doctor`/`reset` with `--json` output.

### P1 — Seeded Data, Tokens & Offline Testing (`US-0027`, `US-0028`, `US-0029`)
3. **Declarative seed** (`config/dev-seed.json`): users, workspace + roles, OIDC clients (existing manifest format), M2M account, webhook subscribers; idempotent via public frontdoors.
4. **Impersonation & token minting**: `/_dev/login-as` and `dev.py token` (user, workspace, M2M).
5. **Dev mailbox & webhook auto-delivery**: file-backed mailbox (enabled via `dev_mailbox_dir` in local mode when SES is unset) with `/_dev/mailbox` and `dev.py mail`; local dispatch loop plus `dev.py webhooks tail` and echo receiver.
6. **`identity_client.testing` (`0.3.0`)**: local issuer, in-memory JWKS client, token minting, webhook signer, pytest fixtures — zero network, with human-approved `0.3.0` package bump.

### P2 — Fidelity & Docs (`US-0028`, `US-0026`)
7. **Configurable upstream IdP endpoints** and a local mock IdP for offline Google/federation flows.
8. **Diataxis docs + Milestone 5 BDD capstone** including the promotion path (SDK kit -> local sandbox -> staging -> production) and an optional external `DATABASE_URL` / Neon branch note.

## What this does not do

- No production infrastructure, CDK, or auth-contract changes; production defaults remain identical.
- No hosted/shared development environment.
- No new third-party dependencies or third-party package version upgrades in `uv.lock`; only the workspace `identity-client` `0.3.0` version entry is updated with human approval.
- No automatic dependency updates (ADR-0020).

## Checkable Outcomes

1. On a freshly cloned repository checkout with Docker running and network egress disabled after dependency sync, `uv run python scripts/dev.py up` provisions the local PostgreSQL 16 database, runs Alembic migrations, serves `GET /healthz?check_db=true` with `200` within 60 seconds, and prints the local issuer, PostgreSQL database name, admin key location, and seeded credentials path.
2. A token minted before a `--reload` restart still verifies against `/.well-known/jwks.json` after the restart.
3. With `APP_ENV=production` (and inside the production `Dockerfile` image and `export_openapi.py` output), every `/_dev/*` path returns `404` and is absent from `openapi.json`; with `app_env=local` plus `AWS_LAMBDA_FUNCTION_NAME`, `AWS_EXECUTION_ENV`, or a non-empty `ssm_parameter_prefix`, application startup raises a configuration error.
4. Two git worktrees running `dev.py up` concurrently bind distinct HTTP ports and isolated per-worktree PostgreSQL databases (`identity_dev_<slug>`) without collisions.
5. Running `dev.py seed` twice yields identical state (idempotent), and the seeded `movie-ranking`-style client completes an OIDC code + PKCE exchange locally.
6. A password-reset request produces a mailbox entry whose link works, and a `user.updated` event reaches a localhost echo receiver with a valid signature without any manual dispatch.
7. `uv build --package identity-client` emits `0.3.0` wheel and sdist artifacts, and a downstream `pytest` suite using `identity_client.testing` passes with network access disabled.
8. `uv run spec-ops health --architecture` reports no `devkit` dependents other than `composition`; `src/devkit/guard.py` mutation score is `>= 80%`.

## Implementing Backlog Tasks

- `TASK-0065`–`TASK-0074`

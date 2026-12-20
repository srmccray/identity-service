# ADR-0022: Local Dev Profile, `devkit` Sandbox Bounded Context, and Production Safety Guard

## Status
Accepted

## Date
2026-12-20

## Context
Extends [ADR-0007](adr-0007-domain-driven-design-and-bounded-contexts.md), [ADR-0012](adr-0012-secret-scanning-and-credential-leak-defense.md), and [ADR-0020](adr-0020-immutable-pinning-cooldown-and-human-reviewed-dependency-updates.md).

Running `identity-service` locally today (`uv run alembic upgrade head` + `uvicorn composition.app:app --reload`) is slow and brittle for anyone building a *new* system against it:

1. `Settings.issuer` defaults to the production issuer, so local tokens claim `https://auth.stephenmccray.com`.
2. An empty `ed25519_signing_keys_json` makes `Ed25519Keyring.from_settings` generate an ephemeral key on every process start, so every `--reload` invalidates all tokens and a downstream app's cached JWKS.
3. Password-reset and invitation emails go to an `InMemoryEmailSender` and are invisible.
4. The webhook outbox is only dispatched by a manual admin call; Google endpoints are hardcoded; there is no seed data; parallel git worktrees/agents collide on port `8000` and the SQLite file.
5. `identity-client` offers no offline test issuer, so a new system cannot unit-test auth without a running server.

Developer conveniences (impersonation, token minting, file mailbox) are dangerous if reachable in production, so safety must be structural, not by convention.

## Decision
1. **Environment profile**: add `Settings.app_env: Literal["local","test","staging","production"]`, **defaulting to `"local"`** for friction-free local developer experience. Every developer feature is additive and active only when `app_env == "local"`. To ensure production, Lambda, and exported OpenAPI contracts never inherit `"local"`, `Dockerfile` sets `ENV APP_ENV=production`, `IdentityServiceStack` sets `APP_ENV` (`production` or stage) on the Lambda environment, and `build_offline_app()` in `src/composition/openapi_export.py` passes `app_env="production"`.
2. **Production safety guard**: a pure policy module `src/devkit/guard.py` decides feature enablement. The app fails closed and refuses to start if `app_env == "local"` while any cloud/Lambda signal is present (`AWS_LAMBDA_FUNCTION_NAME`, `AWS_EXECUTION_ENV`, or non-empty `ssm_parameter_prefix`). The `/_dev/*` router is never mounted when `app_env != "local"`, and no dev route returns anything other than `404` outside local. Additionally, `FileEmailSender` is gated on `dev_mailbox_dir` (non-empty) alongside `app_env == "local"` and empty `ses_source_email` so `Settings(_env_file=None)` preserves `InMemoryEmailSender` in unit/BDD suites (`US-0010`).
3. **New bounded context `devkit`** (`src/devkit`): imported only by `src/composition` (guarded mount). No other bounded context may depend on `devkit` (checked by `spec-ops health --architecture`).
4. **Dev CLI** `scripts/dev.py` (`up`, `doctor`, `seed`, `token`, `mail`, `webhooks`, `reset`): thin, non-interactive, machine-readable (`--json`), stable exit codes, no new dependencies or `[project.scripts]`. State lives in a gitignored per-worktree `.local/` directory (persistent dev keyring, generated admin key, mailbox, seed credentials, and metadata pointing by default to the worktree's isolated database `identity_dev_<worktree_slug>` in local PostgreSQL 16, or `.local/dev.db` when `--db sqlite` is requested). Port is auto-selected per worktree. Secrets are generated at runtime, never committed (ADR-0012).
5. **Declarative seed** (`config/dev-seed.json`) reusing the existing OIDC client manifest format so the same client manifest is promoted to staging/production through `scripts/seed_clients.py`. Seeding is idempotent and applied only through public HTTP/ASGI frontdoors (ADR-0003).
6. **Upstream endpoints are configuration**: Google auth/token/tokeninfo URLs become settings (production defaults unchanged) so a local mock IdP can serve offline social/federation flows.
7. **Offline SDK testing kit**: `identity_client.testing` (local issuer, in-memory JWKS client, token minting, webhook signer, pytest fixtures) built only from existing dependencies. Explicit human architectural approval was granted on 2026-12-20 to bump `identity-client` from `0.2.0` to `0.3.0` (`packages/identity-client/pyproject.toml` and workspace version entry in `uv.lock` via `uv lock --offline` with zero third-party dependency upgrades, per ADR-0011/ADR-0020).
8. **Promotion path** is documented: SDK test kit -> local sandbox -> `IdentityServiceStack-staging` -> production client registration from the same manifest.
9. **Local-first PostgreSQL 16 default (`--db postgres`)**: `scripts/dev.py up` defaults to `--db postgres`, starting a 100% local, digest-pinned PostgreSQL 16 container (`compose.dev.yml`, bound to `127.0.0.1` on a dedicated high port such as `54329` to avoid clashing with host `5432`) and provisioning an isolated per-worktree database (`identity_dev_<worktree_slug>`) via `asyncpg` with zero cloud or external network dependency. `--db sqlite` remains available as an explicit daemon-free fallback (and for fast in-memory `pytest` unit/Hypothesis tests), and an explicit `DATABASE_URL` (e.g., an optional Neon branch) remains supported as a documented override rather than part of the local default loop. `scripts/supply_chain_invariants.py` is extended to scan `compose*.yml` / `docker-compose*.yml` for `@sha256:` image digests.

## Consequences
- **Positive**: one-command, stable, production-isolated local environment; fast inner loop; new systems can be tested at three fidelities; agents in worktrees do not collide; prod safety is verifiable by property tests.
- **Negative**: a new bounded context and mount point to maintain; `Settings` gains fields; dev-only code paths need strong guard tests and mutation coverage (`src/devkit/guard.py` >= 80%).

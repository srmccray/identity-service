# Local Developer Sandbox Reference (`devkit`)

Reference for `scripts/dev.py`, `/_dev/*` endpoints, and environment profile configuration (`ADR-0022`, `PRD-0009`).

## `scripts/dev.py` Subcommands

| Command | Purpose | Key Flags |
|---|---|---|
| `up` | Start local Postgres 16 (or SQLite), persist keys, migrate, seed, run uvicorn | `--db {postgres,sqlite}`, `--port`, `--pg-port`, `--database-url`, `--no-seed`, `--no-reload`, `--check-only`, `--json` |
| `doctor` | Machine-readable sandbox readiness check | `--db`, `--pg-port`, `--json` |
| `reset` | Drop/recreate worktree DB and clear mailbox (`--all` rotates keys) | `--db`, `--pg-port`, `--all`, `--json` |
| `seed` | Apply `config/dev-seed.json` via public frontdoors | `--config`, `--base-url`, `--json` |
| `token` | Mint EdDSA user/workspace or M2M access token | `--user`, `--workspace`, `--ws-role`, `--client`, `--scope`, `--perm`, `--ttl`, `--m2m`, `--json` |
| `mail` | Read or clear `.local/mailbox/` | `--latest`, `--clear`, `--json` |
| `webhooks tail` | Show recent outbox dispatch and echo receiver events | `--limit`, `--json` |

Exit codes: `0` success, `1` general/validation error, `2` environment prerequisite error (e.g., Docker daemon stopped for `--db postgres`).

## Local-Only `/_dev/*` Endpoints (`app_env == "local"` Only)
Outside `app_env == "local"`, `/_dev/*` is never mounted (`404` on all paths and omitted from OpenAPI).

- `GET /_dev/status`: Active profile, issuer, `kid`, and feature flags.
- `GET|POST /_dev/login-as?user=<alias|email>&next=<path>`: Sets portal session + CSRF cookies for local OIDC testing.
- `GET /_dev/mailbox` & `GET /_dev/mailbox/latest`: Lists captured password-reset messages and links.
- `POST /_dev/webhooks/echo` & `GET /_dev/webhooks/deliveries`: Local HMAC-verified webhook echo receiver and delivery log.
- `GET /_dev/upstream-idp/{.well-known/openid-configuration,.well-known/jwks.json,authorize,tokeninfo}` & `POST /_dev/upstream-idp/token`: Offline mock IdP for Google and workspace federation.

## Production Safety Guard (`src/devkit/guard.py`)
- `Settings.app_env` (`local | test | staging | production`, default `local`).
- `Dockerfile` sets `ENV APP_ENV=production`, and `build_offline_app()` exports OpenAPI with `app_env="production"`.
- Startup fails closed (`RuntimeError`) if `app_env == "local"` while `AWS_LAMBDA_FUNCTION_NAME`, `AWS_EXECUTION_ENV`, or a non-empty `ssm_parameter_prefix` is set.

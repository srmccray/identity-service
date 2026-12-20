# Local Sandbox in 5 Minutes

Start a fully seeded, 100% local `identity-service` sandbox backed by PostgreSQL 16 (with persistent signing keys, mailbox, webhook auto-delivery, and mock upstream IdP) in one command.

## Prerequisites
- Python 3.13+ and [`uv`](https://docs.astral.sh/uv/)
- Docker (for the default `--db postgres` local PostgreSQL 16 container)

## Step 1: Start the Local Sandbox
```bash
uv sync --locked
uv run python scripts/dev.py up
```

What `dev.py up` does automatically:
1. Starts the digest-pinned local PostgreSQL 16 container ([`compose.dev.yml`](../../compose.dev.yml)) on `127.0.0.1:54329` and provisions an isolated per-worktree database (`identity_dev_<slug>`).
2. Generates and persists a stable Ed25519 keyring in `.local/dev_signing_keys.json` and a runtime admin key in `.local/admin_api_key` so `--reload` restarts never invalidate tokens or JWKS caches.
3. Selects a deterministic free localhost port per worktree and sets `ISSUER=http://localhost:<port>`.
4. Runs `uv run alembic upgrade head` and seeds [`config/dev-seed.json`](../../config/dev-seed.json) (users, `household` workspace, OIDC clients, M2M account, and webhook echo subscriber).

> Need to run without Docker? Pass `--db sqlite` for the zero-daemon SQLite fallback.

## Step 2: Mint Tokens or Impersonate
```bash
# Mint a workspace-scoped access token for the seeded owner
uv run python scripts/dev.py token --user owner --workspace household --perm movies:write --json

# Or impersonate a seeded user in your browser before starting OIDC PKCE
open "http://localhost:<port>/_dev/login-as?user=owner&next=/account"
```

## Step 3: Inspect Emails, Webhooks, and Health
```bash
uv run python scripts/dev.py mail --latest
uv run python scripts/dev.py webhooks tail --json
uv run python scripts/dev.py doctor --json
```

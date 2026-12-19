# Reference Relying-Party App (`identity-client` 0.2.0)

Minimal FastAPI integration template for `movie-ranking` v2 and future sibling apps connecting to `https://auth.stephenmccray.com`.

## What It Demonstrates
1. **OIDC Authorization Code + S256 PKCE** (`GET /login` -> `GET /auth/callback`) with zero embedded login/register pages or password tables.
2. **Offline `EdDSA` JWKS verification** (`GET /api/me`) via `create_principal_dependency(...)` with zero per-request identity DB queries.
3. **Workspace RBAC enforcement** (`POST /api/movies`) via `require_permission("movies:write")`.
4. **Signed lifecycle webhook verification** (`POST /webhooks/identity`) via `verify_webhook_signature(...)`, tombstoning deleted user IDs on `user.deleted`.

## Quickstart
1. Seed your client manifest against `auth.stephenmccray.com`:
   ```bash
   uv run python scripts/seed_clients.py \
     --config config/clients.movie-ranking.json \
     --base-url https://auth.stephenmccray.com \
     --dry-run
   ```
2. Install `identity-client` `0.2.0` (built via `uv build --package identity-client`).
3. Wire `create_reference_app(...)` from `examples/reference-app/app.py` into your FastAPI service.

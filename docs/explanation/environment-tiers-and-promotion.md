# Environment Tiers and Promotion Path

How a downstream application progresses from offline unit tests to production `auth.stephenmccray.com` without changing auth code or client manifests.

## The Four Tiers

| Tier | Identity Provider | Database | Key & Secret Source |
|---|---|---|---|
| **1. Unit Tests** | `identity_client.testing.LocalIssuer` (in-memory) | None | Ephemeral in-memory Ed25519 |
| **2. Local Sandbox** | `scripts/dev.py up` (`app_env="local"`) | Local PostgreSQL 16 (`compose.dev.yml`, per-worktree DB) | `.local/dev_signing_keys.json` & `.local/seed-credentials.json` |
| **3. Staging** | `IdentityServiceStack-staging` (`app_env="staging"`) | Staging PostgreSQL | AWS SSM `/identity-service/staging/` |
| **4. Production** | `https://auth.stephenmccray.com` (`app_env="production"`) | Production Neon PostgreSQL | AWS SSM `/identity-service/prod/` |

## Promoting a Client Manifest
1. Define your app's OIDC client in `config/clients.<app>.json` (following [`config/clients.movie-ranking.json`](../../config/clients.movie-ranking.json)) with both `http://localhost:...` and production `https://...` redirect URIs.
2. Reference that manifest in `config/dev-seed.json` so `scripts/dev.py up` seeds it locally.
3. When ready for staging or production, promote the **exact same manifest** using `scripts/seed_clients.py --dry-run` followed by `--apply`.
4. Your application code only changes `IdentityClientConfig(issuer=..., audience=...)` via environment variables.

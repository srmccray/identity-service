---
title: "Machine-to-Machine (M2M), Workers & Automated Processes"
bounded_context: "authn"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0002"
governing_story: "US-0009, US-0016, US-0017"
---

# Machine-to-Machine (M2M), Workers & Automated Processes

Authenticate non-interactive processes—background workers, cron jobs, ETL pipelines, and internal microservices—using scoped **service accounts** and **rotatable API keys** exchanged for short-lived `EdDSA` access tokens (`amr: ["m2m"]`).

> **Local Sandbox Tip**: In local development (`uv run python scripts/dev.py up`), a seeded M2M service account is created automatically (`config/dev-seed.json`) and you can mint M2M tokens directly via `uv run python scripts/dev.py token --m2m --scope metrics:read --json`.

---

## 1. Create a Service Account

Authenticate as a user (or operator session) and define the maximum allowed scopes and audiences:

```bash
curl -sS -X POST https://auth.stephenmccray.com/v1/service-accounts \
  -H "Authorization: Bearer $USER_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "nightly-recommendations-worker",
    "allowed_scopes": ["movies:read", "metrics:write"],
    "allowed_audiences": ["movie-ranking-web"]
  }'
```

Pass `"workspace_id": "<ws-id>"` if the service account should be scoped to a specific workspace.

## 2. Issue a Rotatable API Key

The raw key (`ids_live_<prefix>_<secret>`) is returned **once** and stored exclusively as its prefix plus a SHA-256 hash:

```bash
curl -sS -X POST "https://auth.stephenmccray.com/v1/service-accounts/${SA_ID}/api-keys" \
  -H "Authorization: Bearer $USER_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"label": "prod-2026-q4", "expires_in_days": 90}'
```

Store the returned key in your secret manager (e.g., AWS SSM `SecureString` or GitHub Actions Secret). Never commit it to source control.

## 3. Exchange the API Key for an `EdDSA` Access Token

### Option A — JSON M2M Endpoint (`POST /v1/auth/m2m/token`)

Requested scopes must be a **strict subset** of the service account's `allowed_scopes` (over-scoped requests return HTTP `403`):

```python
import os
import httpx

async def fetch_m2m_token(
    issuer: str = "https://auth.stephenmccray.com",
    audience: str = "movie-ranking-web",
    scope: str = "movies:read",
) -> str:
    async with httpx.AsyncClient(base_url=issuer, timeout=10.0) as client:
        resp = await client.post(
            "/v1/auth/m2m/token",
            json={
                "api_key": os.environ["IDENTITY_M2M_API_KEY"],
                "scope": scope,
                "audience": audience,
            },
        )
        resp.raise_for_status()
        return str(resp.json()["access_token"])
```

### Option B — Standard OAuth2 `client_credentials` (`POST /oauth/token`)

```bash
curl -sS -X POST https://auth.stephenmccray.com/oauth/token \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "grant_type=client_credentials" \
  -d "client_id=<service-account-client-id>" \
  -d "client_secret=<ids-live-api-key>" \
  -d "scope=movies:read"
```

## 4. Verify M2M Tokens in Downstream APIs

M2M access tokens are standard `EdDSA` JWTs verified offline via `/.well-known/jwks.json`. Enforce both audience and scope (and optionally verify `"m2m" in principal.amr`):

```python
from fastapi import Depends, HTTPException, status
from identity_client import Principal, require_scopes

@app.get("/internal/movies-export")
async def export_movies(
    principal: Principal = Depends(
        require_scopes("movies:read", principal_dep=current_principal)
    ),
) -> dict:
    if "m2m" not in principal.amr:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="M2M credential required.",
        )
    return {"service_account": principal.sub, "scopes": principal.scopes}
```

## 5. Rotate & Revoke API Keys Zero-Downtime

1. Issue a new key via `POST /v1/service-accounts/{sa_id}/api-keys` (e.g., `"label": "prod-2027-q1"`).
2. Roll out the new key to your worker's secret store and verify fresh tokens are minted.
3. List active keys (`GET /v1/service-accounts/{sa_id}/api-keys`) to confirm the old `key_id`.
4. Immediately revoke the old key:

```bash
curl -sS -X DELETE \
  "https://auth.stephenmccray.com/v1/service-accounts/${SA_ID}/api-keys/${OLD_KEY_ID}" \
  -H "Authorization: Bearer $USER_ACCESS_TOKEN"
```

Revoked keys fail immediately with HTTP `401`.

## 6. Operational Automation Scripts (`scripts/`)

| Script | Typical Process / Cron | Purpose |
|---|---|---|
| `scripts/seed_clients.py` | App onboarding / release | Declarative idempotent OIDC client upsert (`--dry-run` / `--apply`) |
| `scripts/rotate_signing_key.py` | Periodic security ops | Zero-downtime overlapping `Ed25519` keyring rotation & pruning |
| `uv run platform-ci smoke-check` | Post-deploy / 6-hourly canary | Deep `/healthz?check_db=true`, JWKS, OIDC discovery, and Portal `/` probe |
| `uv run platform-ci dependency-audit` | Monthly review | Cooldown cutoff calculator (`>= 7 days`) & manual refresh command generator |
| `scripts/export_openapi.py` | Contract checks / SDK codegen | Deterministic offline `openapi.json` export |

## Specifications & Traceability
- **API Reference**: [Complete HTTP API Reference](../../reference/api-endpoints.md)
- **Downstream Integration**: [End-to-End Integration Guide](../sdk/integration-guide.md)
- **Governing PRD**: [PRD-0002](../../project/product/shipped/prd-0002-workspaces-rbac-passkeys-mfa-and-m2m.md)
- **User Story**: [US-0009](../../project/user_stories/accepted/us-0009-passkeys-totp-mfa-m2m-keys-and-oidc-federation.md)

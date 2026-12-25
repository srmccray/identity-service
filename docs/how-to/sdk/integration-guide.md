---
title: "End-to-End Downstream App Integration Guide"
bounded_context: "sdk"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0005"
governing_story: "US-0002, US-0004, US-0005, US-0008, US-0016"
---

# End-to-End Downstream App Integration Guide

Connect any web app, API backend, or microservice (Python/FastAPI, TypeScript/Node, Go, Rust) to `https://auth.stephenmccray.com` with **zero embedded login pages**, **zero per-request user DB lookups**, and **signed lifecycle webhooks**.

For a complete runnable Python example, see `examples/reference-app/app.py`.

---

## 1. Register Your OIDC Client

Define your application in a declarative JSON manifest, modeled on `config/clients.movie-ranking.json` or `config/clients.local-weather.json` (a Google-only BFF client whose callback is `/api/v1/auth/callback`). Every `config/clients.*.json` must use a unique `client_id`, and HTTPS for every non-loopback redirect; `tests/test_client_manifests_bdd.py` enforces both:

```json
{
  "clients": [
    {
      "client_id": "my-app-web",
      "display_name": "My App",
      "redirect_uris": [
        "https://app.stephenmccray.com/auth/callback",
        "http://localhost:5173/auth/callback"
      ],
      "allowed_scopes": ["openid", "profile", "email", "offline_access"],
      "logo_url": null,
      "accent_color": "#a855f7",
      "is_public": true
    }
  ]
}
```

Seed idempotently via `scripts/seed_clients.py` (or directly via `POST /v1/admin/clients` with `X-Admin-Key`):

```bash
uv run python scripts/seed_clients.py \
  --config config/clients.my-app.json \
  --base-url https://auth.stephenmccray.com \
  --admin-key "$IDENTITY_ADMIN_API_KEY" \
  --dry-run

# Repeat with --apply to create/update
```

---

## 2. Browser Login: OIDC Authorization Code + `S256` PKCE

1. Generate a random `code_verifier` (43–128 chars), compute `code_challenge = BASE64URL(SHA256(code_verifier))` (strip `=`), and generate a CSRF `state` token stored in your session/cookie.
2. Redirect the browser to:

```text
https://auth.stephenmccray.com/oauth/authorize
  ?response_type=code
  &client_id=my-app-web
  &redirect_uri=https://app.stephenmccray.com/auth/callback
  &scope=openid%20profile%20email%20offline_access
  &state=<csrf-state>
  &code_challenge=<s256-challenge>
  &code_challenge_method=S256
```

   - **Silent SSO**: Add `&prompt=none` to check for an active `auth.stephenmccray.com` session without showing login UI (redirects with `error=login_required` if unauthenticated).
3. On `/auth/callback?code=...&state=...`, validate `state` and exchange the single-use `code` server-side:

```bash
curl -sS -X POST https://auth.stephenmccray.com/oauth/token \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "grant_type=authorization_code" \
  -d "client_id=my-app-web" \
  -d "code=<authorization-code>" \
  -d "redirect_uri=https://app.stephenmccray.com/auth/callback" \
  -d "code_verifier=<code-verifier>"
```

4. Refresh tokens are **single-use and rotating**. Calling `POST /oauth/token` with `grant_type=refresh_token` returns a new `access_token` + `refresh_token` pair; replaying a previously consumed refresh token revokes the entire session family.

---

## 3. Stateless Offline `EdDSA` (`Ed25519`) JWT Verification

### Option A — Python / FastAPI (`identity-client` `0.4.0`)

Build the wheel (`uv build --package identity-client`) or install via UV workspace, then wire `create_principal_dependency` (or mount `build_bff_router` for a Stateless Cookie BFF, and use `identity_client.testing.LocalIssuer` + `TestPrincipal` for offline tests—see [Test a New System Locally](test-new-system-locally.md)):

```python
from fastapi import Depends, FastAPI
from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    Principal,
    create_principal_dependency,
    require_permission,
    require_roles,
    require_scopes,
)

cfg = IdentityClientConfig(
    issuer="https://auth.stephenmccray.com",
    audience="my-app-web",
    cache_ttl_seconds=300,
    refresh_cooldown_seconds=5,
)
verifier = JWTVerifier(cfg, jwks_client=JWKSClient(cfg))
current_principal = create_principal_dependency(verifier)

app = FastAPI()

@app.get("/api/me")
async def get_me(p: Principal = Depends(current_principal)) -> dict:
    return {"sub": p.sub, "email": p.email, "ws_id": p.ws_id, "perms": p.perms}

@app.post("/api/items")
async def create_item(
    p: Principal = Depends(require_permission("items:write", principal_dep=current_principal)),
) -> dict:
    return {"created_by": p.sub}

@app.get("/api/admin")
async def admin_only(
    p: Principal = Depends(require_roles("admin", principal_dep=current_principal)),
) -> dict:
    return {"admin": p.sub}

@app.get("/api/metrics")
async def metrics(
    p: Principal = Depends(require_scopes("metrics:read", principal_dep=current_principal)),
) -> dict:
    return {"scopes": p.scopes}
```

### Option B — Non-Python Services (TypeScript/Node, Go, Rust)

Any standards-compliant JWT library verifies tokens offline against CloudFront-cached `/.well-known/jwks.json`:

1. Fetch and cache `https://auth.stephenmccray.com/.well-known/jwks.json` (TTL `300s`).
2. **Allow only `alg: "EdDSA"`** (`Ed25519` OKP keys). Reject `none`, `HS256`, `RS256`, etc.
3. Verify `iss === "https://auth.stephenmccray.com"`, `aud` contains your `client_id`, and `exp` has not elapsed.
4. If the token header `kid` is unknown, refresh JWKS **at most once per cooldown window** (e.g., `5s`) to pick up overlapping key rotations cleanly.

TypeScript example using `jose`:

```ts
import { createRemoteJWKSet, jwtVerify } from "jose";

const ISSUER = "https://auth.stephenmccray.com";
const JWKS = createRemoteJWKSet(new URL(`${ISSUER}/.well-known/jwks.json`));

export async function verifyAccessToken(token: string, audience: string) {
  const { payload } = await jwtVerify(token, JWKS, {
    issuer: ISSUER,
    audience,
    algorithms: ["EdDSA"],
  });
  return payload; // { sub, email, amr, scopes, roles, ws_id, workspace_id, ws_role, perms }
}
```

---

## 4. Workspaces & RBAC

- **Workspace-scoped tokens**: Call `POST /v1/auth/workspace-token` with a valid user Bearer token and `{"workspace_id": "...", "client_id": "my-app-web"}` to receive an `EdDSA` access token enriched with `ws_id`, `workspace_id`, `ws_role`, and sorted `perms`.
- **Offline permission enforcement**: `require_permission("watchlist:write")` supports exact matches and wildcards (`watchlist:*`, `*:*`), returning HTTP `403` when missing.
- **Online policy evaluation**: When you need real-time checks without waiting for token refresh, call `POST /v1/authz/evaluate` with `{"subject_id", "permission", "workspace_id", "client_id"}`.

---

## 5. Receiving & Verifying Signed Lifecycle Webhooks

Because downstream apps do not own the `users` table, subscribe to signed webhooks (e.g., `user.deleted`, `user.updated`) so you can clean up or tombstone local foreign keys.

1. Register a webhook endpoint via `POST /v1/admin/webhooks` (with `X-Admin-Key`) and store the one-time `signing_secret`.
2. Verify the `X-Identity-Signature` header (`t=<unix>,v1=<hex>`) over the exact raw request bytes:
   - Signed message: `<unix_timestamp>.<raw_request_body_bytes>`
   - Digest: lowercase hex `HMAC-SHA256(signing_secret, signed_message)`
   - Compare with constant-time comparison (`hmac.compare_digest` / `crypto.timingSafeEqual`).
   - Reject timestamps older or newer than `300` seconds.
   - Deduplicate deliveries using `event_id` (retries preserve `event_id`).
3. Failed deliveries enter the outbox DLQ and can be inspected/replayed via `/v1/admin/webhooks/outbox` (see [Admin & DLQ Runbook](../audit/index.md)).

---

## 6. Migrating Legacy Users (Preserving UUIDs & `bcrypt` Hashes)

Import existing users idempotently via `POST /v1/admin/migrations/users` (`X-Admin-Key`) preserving original `UUID`s, `$2a$`/`$2b$` `bcrypt` hashes (transparently upgraded to Argon2id on first login), and `google_id` bindings.

## Specifications & Traceability
- **API Endpoint Reference**: [Complete HTTP API Reference](../../reference/api-endpoints.md)
- **M2M & Automated Processes**: [M2M & Automation Guide](../authn/m2m-and-automation.md)
- **Governing PRDs**: [PRD-0001](../../project/product/shipped/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md), [PRD-0002](../../project/product/shipped/prd-0002-workspaces-rbac-passkeys-mfa-and-m2m.md), [PRD-0005](../../project/product/shipped/prd-0005-container-lambda-integration-kit-and-admin-ops.md)

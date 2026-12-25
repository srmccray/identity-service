---
title: "Python & FastAPI Resource-Server SDK How-To Guides"
bounded_context: "sdk"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0001"
governing_story: "US-0005"
---

# Python & FastAPI Resource-Server SDK (`identity-client`)

Integrate downstream FastAPI services (such as `movie-ranking` v2) with `identity-service` (`https://auth.stephenmccray.com`) using **zero database queries per API request** and **signed `user.deleted` lifecycle webhooks**.

## 1. Zero-DB Token Verification (`CurrentPrincipal`)

```python
from fastapi import Depends, FastAPI
from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    Principal,
    create_principal_dependency,
)

config = IdentityClientConfig(
    issuer="https://auth.stephenmccray.com",
    audience="movie-ranking-web",
)
jwks_client = JWKSClient(config)
verifier = JWTVerifier(config, jwks_client=jwks_client)
CurrentPrincipal = create_principal_dependency(verifier)

app = FastAPI()

@app.get("/api/v1/rankings/")
async def list_rankings(principal: Principal = Depends(CurrentPrincipal)) -> dict[str, str]:
    return {"user_id": principal.sub, "email": principal.email or ""}
```

- `JWKSClient` caches `/.well-known/jwks.json` in memory (`cache_ttl_seconds=300`) and performs a single-flight refresh on unknown `kid` rotation gated by `refresh_cooldown_seconds`.
- `JWTVerifier` enforces `alg == "EdDSA"`, `iss`, `aud`, and `exp` offline with zero SQL queries.

## 2. Handling Signed `user.deleted` Webhooks

```python
from fastapi import Header, HTTPException, Request
from identity_client import WebhookVerificationError, verify_webhook_signature

@app.post("/webhooks/identity")
async def on_identity_webhook(
    request: Request,
    x_identity_signature: str = Header(...),
) -> dict[str, bool]:
    body = await request.body()
    try:
        event = verify_webhook_signature(
            webhook_secret,
            body,
            x_identity_signature,
            tolerance_seconds=300,
        )
    except WebhookVerificationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    if event.event_type == "user.deleted":
        deleted_user_id = event.data["sub"]
        # Delete rankings/watches owned by deleted_user_id
    return {"ok": True}
```

## 3. Downstream App Quickstart (`movie-ranking` v2)

Even before `movie-ranking` v2 exists, the full integration kit is ready:

1. **Seed the OIDC client declaratively** (idempotent `--dry-run` / `--apply`):
   ```bash
   uv run python scripts/seed_clients.py \
     --config config/clients.movie-ranking.json \
     --base-url https://auth.stephenmccray.com \
     --admin-key "$IDENTITY_ADMIN_API_KEY" \
     --dry-run
   ```
2. **Build `identity-client` `0.4.0`**:
   ```bash
   uv build --package identity-client
   ```
3. **Prototype & test locally** before registering in production:
   - Offline unit tests with `LocalIssuer` and `sign_test_webhook`: see [Test a New System Locally](test-new-system-locally.md)
   - Full local Postgres 16 sandbox (`scripts/dev.py up`): see [Local Sandbox in 5 Minutes](../../tutorials/02-local-sandbox-in-5-minutes.md)
4. **Follow the standalone reference app**: inspect `examples/reference-app/app.py` (OIDC + S256 PKCE login/callback, offline `CurrentPrincipal` JWKS verification, `require_permission("movies:write")`, and signed `user.deleted` webhook verification).
5. **Run Playwright headless Chromium E2E tests** against the Hosted Portal SPA:
   ```bash
   uv run playwright install chromium
   uv run pytest tests/e2e/
   ```

## Specifications & Traceability
- **Local Prototyping & Offline Testing**: [Test a New System Locally](test-new-system-locally.md)
- **Full Integration Walkthrough**: [End-to-End Downstream App Integration Guide](integration-guide.md)
- **M2M Workers & Scripts**: [M2M & Automation Guide](../authn/m2m-and-automation.md)
- **Complete API Reference**: [HTTP API, Claims & Error Reference](../../reference/api-endpoints.md)
- **Governing PRDs**: [PRD-0001](../../project/product/shipped/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md), [PRD-0005](../../project/product/shipped/prd-0005-container-lambda-integration-kit-and-admin-ops.md), [PRD-0009](../../project/product/shipped/prd-0009-local-developer-experience-and-integration-sandbox.md)
- **User Stories**: [US-0005](../../project/user_stories/accepted/us-0005-zero-db-jwks-and-webhook-verification-fastapi-sdk.md), [US-0016](../../project/user_stories/accepted/us-0016-downstream-integration-kit-client-seeding-and-playwright-e2e.md)

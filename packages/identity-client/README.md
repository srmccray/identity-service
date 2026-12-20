# `identity-client` (`0.3.0`)

Zero-DB Python & FastAPI verifier SDK for [`identity-service`](https://auth.stephenmccray.com). Verifies `EdDSA` (`Ed25519`) JWTs offline via CloudFront-cached `/.well-known/jwks.json`, enforces RBAC permissions/roles/scopes, and validates `HMAC-SHA256` lifecycle webhooks.

## Build & Install

```bash
# Build wheel from the repository root
uv build --package identity-client
```

## Quickstart

```python
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    Principal,
    WebhookVerificationError,
    create_principal_dependency,
    require_permission,
    require_roles,
    require_scopes,
    verify_webhook_signature,
)

cfg = IdentityClientConfig(
    issuer="https://auth.stephenmccray.com",
    audience="movie-ranking-web",
)
verifier = JWTVerifier(cfg, jwks_client=JWKSClient(cfg))
current_principal = create_principal_dependency(verifier)

app = FastAPI()

@app.get("/api/me")
async def read_me(principal: Principal = Depends(current_principal)) -> dict:
    return {
        "sub": principal.sub,
        "email": principal.email,
        "ws_id": principal.ws_id,
        "ws_role": principal.ws_role,
        "perms": principal.perms,
        "amr": principal.amr,
    }

@app.post("/api/movies")
async def create_movie(
    principal: Principal = Depends(
        require_permission("movies:write", principal_dep=current_principal)
    ),
) -> dict:
    return {"ok": True, "sub": principal.sub}

@app.post("/webhooks/identity")
async def on_webhook(
    request: Request,
    x_identity_signature: str = Header(...),
) -> dict:
    body = await request.body()
    try:
        event = verify_webhook_signature("<webhook-secret>", body, x_identity_signature)
    except WebhookVerificationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return {"event_id": event.event_id, "event_type": event.event_type}
```

## Key Exports
- `IdentityClientConfig`, `JWKSClient`, `JWTVerifier`, `Principal`, `TokenVerificationError`
- `create_principal_dependency(verifier, cookie_name=None, csrf_cookie_name="csrf_token", csrf_header_name="X-CSRF-Token")`
- `require_permission(*perms, principal_dep=...)`, `require_roles(*roles, principal_dep=...)`, `require_scopes(*scopes, principal_dep=...)`
- `sign_webhook_payload`, `verify_webhook_signature`, `LifecycleWebhookEvent`, `WebhookVerificationError`
- `identity_client.testing`: `LocalIssuer`, `create_test_issuer`, `sign_test_webhook` (offline JWT & webhook test kit)

See the [End-to-End Integration Guide](../../docs/how-to/sdk/integration-guide.md), [Local Testing Guide](../../docs/how-to/sdk/test-new-system-locally.md), and [`examples/reference-app/`](../../examples/reference-app/README.md).

---
title: How to Test a New System Against Local Identity
diataxis_type: how-to
---

# How to Test a New System Against Local Identity

Build and verify a brand-new FastAPI or web application against `identity-service` before registering it in production.

## 1. Fast Offline Unit Tests (`identity_client.testing`)
Use `LocalIssuer`, `TestPrincipal`, `create_test_principal_dependency`, and `sign_test_webhook` from `identity-client` `0.4.0` to test JWT verification, OIDC PKCE + rotating refresh BFF flows, RBAC permissions, key rotation, and webhooks with zero running server or network calls:

```python
from identity_client.testing import LocalIssuer, sign_test_webhook

issuer = LocalIssuer(issuer="https://id.offline.test", audience="my-new-app")
verifier = issuer.verifier()

token = issuer.mint_token(
    sub="user-1",
    ws_id="ws-1",
    ws_role="editor",
    perms=("items:write",),
)
body, headers = sign_test_webhook("wh-secret", "user.deleted", {"user_id": "user-1"})
```

## 2. Full Integration Against the Local Sandbox
1. Start the local PostgreSQL 16 sandbox:
   ```bash
   uv run python scripts/dev.py up
   ```
2. Point your new app's `IdentityClientConfig` at the printed local issuer (`http://localhost:<port>`).
3. Add your new app's OIDC client manifest (matching `config/clients.movie-ranking.json`) and apply it with `scripts/dev.py seed`.
4. Exercise password resets (`dev.py mail --latest`), webhook deliveries (`dev.py webhooks tail` / `/_dev/webhooks/echo`), and Google/federation flows (`/_dev/upstream-idp`).

## 3. Optional External `DATABASE_URL` / Neon Override
For pre-staging Neon-specific checks, pass `--database-url` (or set `DATABASE_URL`) when running `dev.py up`, using an ephemeral Neon branch (`neon.ts` `ttl: "7d"`).

## Specifications & Traceability
- **Local Sandbox Tutorial**: [Local Sandbox in 5 Minutes](../../tutorials/02-local-sandbox-in-5-minutes.md)
- **Devkit CLI & Endpoints**: [Devkit Reference](../../reference/devkit/index.md)
- **Promotion to Staging/Prod**: [Environment Tiers & Promotion](../../explanation/environment-tiers-and-promotion.md)
- **Governing PRD & ADR**: [PRD-0009](../../project/product/shipped/prd-0009-local-developer-experience-and-integration-sandbox.md), [ADR-0022](../../project/adrs/accepted/adr-0022-local-dev-profile-devkit-sandbox-and-prod-safety-guard.md)

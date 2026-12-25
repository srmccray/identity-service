---
title: "identity-client SDK RBAC & Offline Verification Reference"
bounded_context: "sdk"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0002"
governing_story: "US-0005, US-0008"
---

# `identity-client` SDK Reference (`sdk`)

Installable FastAPI verifier SDK performing zero-DB offline `EdDSA` JWT verification, webhook signature verification, and Milestone 2 RBAC permission checks.

## `Principal` Fields

- `sub`, `email`, `aud`, `iss`, `jti`, `exp`
- `roles`, `scopes`, `amr` (`pwd`, `otp`, `hwk`, `m2m`)
- `ws_id` / `workspace_id`, `ws_role`, `perms`

## FastAPI Dependencies & Stateless Cookie BFF

- `create_principal_dependency(verifier, cookie_name=...)`
- `BFFConfig`, `build_bff_router(config, verifier, ...)`, `create_bff_principal_dependency(config, verifier)` — mounts `/login`, `/callback`, `/resume`, `/refresh`, `/logout`, `/me` with `S256` PKCE, double-submit CSRF, optional `owner_emails` allowlist, and optional CloudFront `viewerGate` HS256 site cookie.
- `SiteKeyRing`, `ReloadingKeyRing`, `build_site_key_ring_source`, `mint_site_token`, `verify_site_token`, and `python -m identity_client.site_key_ops` (`init`, `sync`, `rotate`, `retire`, `revoke-all`, `status`).
- `require_scopes(*scopes, principal_dep=...)`
- `require_roles(*roles, principal_dep=...)`
- `require_permission(*permissions, principal_dep=...)` — enforces exact or wildcard (`resource:*`, `*:*`) permissions offline, returning HTTP `403 Forbidden` when missing.

## Offline Testing Kit (`identity_client.testing`)

- `LocalIssuer(issuer, audience, kid="test-kid-1")`: generates ephemeral Ed25519 keys, exposes `.jwks()`, `.verifier()`, `.mint_token(...)`, `.issue_authorization_code(...)`, `.mock_transport()` (JWKS + `POST /oauth/token` PKCE/refresh), and `.rotate_key(...)`.
- `TestPrincipal(...)` & `create_test_principal_dependency(principal)`: FastAPI dependency override returning a deterministic `Principal` without HTTP calls.
- `sign_test_webhook(secret, event_type, payload)`: builds signed webhook `(body, headers)` pairs compatible with `verify_webhook_signature(...)`.
- See [How to Test a New System Against Local Identity](../../how-to/sdk/test-new-system-locally.md).

## Packaging & Reference Integration (`0.4.0`)

- Package version: `0.4.0` (`packages/identity-client/pyproject.toml`, `identity_client.__version__`)
- Build command: `uv build --package identity-client`
- Client manifest: `config/clients.movie-ranking.json`
- Seeder CLI: `scripts/seed_clients.py` (`--config`, `--base-url`, `--admin-key`, `--dry-run`, `--apply`)
- Reference app: `examples/reference-app/app.py`
- Full integration guide: [End-to-End Downstream App Integration Guide](../../how-to/sdk/integration-guide.md)
- Complete API reference: [HTTP API Reference](../api-endpoints.md)

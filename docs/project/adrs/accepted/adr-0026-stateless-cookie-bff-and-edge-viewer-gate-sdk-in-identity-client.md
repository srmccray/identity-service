# ADR-0026: Stateless Cookie BFF and Edge Viewer-Gate SDK in `identity-client`

## Status
Accepted

## Date
2026-12-25

## Context
Downstream FastAPI applications (`movie-ranking-v2`, `local-weather`, and future services bootstrapped from `project-template`) previously duplicated ~500 lines of security-critical authentication plumbing outside `identity-client`:
- Stateless Cookie Backend-for-Frontend (BFF) OIDC Authorization Code + `S256` PKCE routes (`/login`, `/callback`, `/resume`, `/refresh`, `/logout`, `/me`), HMAC-signed short-lived state cookies, `sanitize_return_to` open-redirect guards, CSRF double-submit verification, and `OWNER_EMAILS` allowlist checks.
- Companion HS256 edge site-session cookie minting, `SiteKeyRing` / `ReloadingKeyRing`, and zero-downtime SSM + CloudFront KeyValueStore key-rotation tooling (`site_key_ops`) paired with `@srmccray/platform-cdk`'s `viewerGate`.
- Offline `POST /oauth/token` PKCE + rotating refresh token testing support and `TestPrincipal` dependency overrides.

Keeping this code copied across consumer repositories causes security drift and forces every new service to re-implement and re-test identical auth flows.

## Decision
1. **Upstream BFF & Edge Gate Modules into `packages/identity-client`:**
   - `identity_client.bff_session`: pure, zero-I/O PKCE `S256`, `sanitize_return_to`, signed OIDC state tokens, CSRF constant-time comparison, and owner-email allowlist helpers.
   - `identity_client.bff`: `BFFConfig`, `BFFUserResponse`, `set_bff_session_cookies`, `clear_bff_session_cookies`, `create_bff_principal_dependency`, and `build_bff_router` supporting both multi-user apps (`owner_emails=None`) and owner-private apps (`owner_emails=frozenset(...)`), with optional edge site-cookie minting.
   - `identity_client.site_gate`: `SiteKeyRing`, `mint_site_token`, `verify_site_token`, `ReloadingKeyRing`, and `build_site_key_ring_source` matching `@srmccray/platform-cdk`'s `cloudfront-js-2.0` `viewerGate`.
   - `identity_client.site_key_ops`: `RingStore`/`EdgeKeys` protocols and `python -m identity_client.site_key_ops` CLI enforcing KVS-before-SSM on key addition and SSM-before-KVS on key retirement/revocation.
   - `identity_client.testing`: backwards-compatible `LocalIssuer` extended with `issue_authorization_code` and `POST /oauth/token` PKCE + rotating refresh family support, plus `TestPrincipal` and `create_test_principal_dependency`.
2. **Zero New Third-Party Dependencies & Full `0.3.0` Compatibility:**
   - Keep `packages/identity-client/pyproject.toml` runtime dependencies unchanged (`boto3` remains optional and lazy-imported behind `Protocol` seams).
   - Preserve all existing `0.3.0` exports, signatures, and behaviors.
3. **Minor Release `0.4.0`:**
   - Bump `packages/identity-client` from `0.3.0` to `0.4.0` and update only the workspace `identity-client` entry in `uv.lock` via `uv lock --offline` (`ADR-0020`).
   - Ship as `identity-client-v0.4.0` via `ADR-0025` so downstream consumers receive an automated pin-bump PR.

## Consequences
- **Positive**: Downstream services and `project-template` wire a complete, audited Stateless Cookie BFF and optional CloudFront `viewerGate` in ~25 lines of configuration, tested offline with `LocalIssuer` and `TestPrincipal`.
- **Negative**: `identity-client` expands from pure resource-server verification to include optional FastAPI BFF routing and AWS `viewerGate` companion helpers; consumers that only verify Bearer JWTs continue using the unchanged `0.3.0` surface.

---
id: '0012'
title: Upstream Stateless Cookie BFF & Edge Viewer-Gate SDK in identity-client
status: Shipped
shipped_date: 2026-12-25
created: 2026-12-25
target_persona: Priya, Nina
component: sdk
---

# PRD-0012 — Upstream Stateless Cookie BFF & Edge Viewer-Gate SDK in `identity-client`

## Who this is for

- **Priya (Downstream App Architect)**: Operates `movie-ranking-v2` and `local-weather` and wants one audited, versioned implementation of the Stateless Cookie BFF, CSRF/open-redirect guards, and `@srmccray/platform-cdk` `viewerGate` companion tooling instead of copying 500+ lines per repo.
- **Nina (New-System Prototyper)**: Spins up new FastAPI services (including `project-template`) and needs drop-in BFF auth routes, optional edge site-cookie support, and offline OIDC code/refresh + `TestPrincipal` testing fixtures.

## What the person cannot do today

- `identity-client` (`0.3.0`) only provides stateless JWT/webhook verification (`JWTVerifier`, `create_principal_dependency`, `verify_webhook_signature`) and token-minting `LocalIssuer`.
- Every downstream FastAPI app has to copy and maintain its own `/api/v1/auth/*` BFF router, PKCE state-cookie signing, `OWNER_EMAILS` allowlist, HS256 `viewerGate` cookie minter, `ReloadingKeyRing`, and `rotate_site_key.py` CLI.
- `LocalIssuer` does not handle `POST /oauth/token` PKCE code exchange or rotating refresh tokens offline, and `TestPrincipal` / `create_test_principal_dependency` are documented in SDK docs without being exported in `identity_client.testing`.

## What good looks like

1. `identity-client` `0.4.0` exports `BFFConfig`, `build_bff_router`, `create_bff_principal_dependency`, `bff_session` pure helpers, `site_gate` (`SiteKeyRing`, `ReloadingKeyRing`, `mint_site_token`, `verify_site_token`, `build_site_key_ring_source`), and `python -m identity_client.site_key_ops`.
2. `identity_client.testing` exports `TestPrincipal`, `create_test_principal_dependency`, and `LocalIssuer.issue_authorization_code` + offline `POST /oauth/token` PKCE and rotating-refresh family handling while remaining 100% backwards compatible with `0.3.0`.
3. Zero new third-party dependencies are added to `packages/identity-client/pyproject.toml`, and `uv build --package identity-client` emits `0.4.0` wheel and sdist artifacts.
4. `identity-client-v0.4.0` is released automatically via `ADR-0025` and verified cleanly against `movie-ranking-v2` and `local-weather`.

## What this does not do

- Does not migrate `movie-ranking-v2` or `local-weather` in this repository (they receive `identity-client-v0.4.0` via automated pin-bump PRs and adopt the new modules on their own schedules).
- Does not change `identity-service` server endpoints or database schemas.

## Linked User Stories

- [`US-0035`: Reusable Stateless Cookie BFF, Edge Viewer-Gate, and Offline BFF Testing in identity-client](../../user_stories/accepted/us-0035-reusable-stateless-cookie-bff-and-edge-viewer-gate-in-identity-client.md)

## Implementing Backlog Tasks

- [`TASK-0090`: Extract Stateless Cookie BFF and Edge Viewer-Gate SDK into identity-client 0.4.0](../../backlog/complete/0090-extract-stateless-cookie-bff-and-edge-viewer-gate-into-identity-client.md)

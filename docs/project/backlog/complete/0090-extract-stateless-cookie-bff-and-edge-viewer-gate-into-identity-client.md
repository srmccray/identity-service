---
id: '0090'
title: "Extract Stateless Cookie BFF and Edge Viewer-Gate SDK into identity-client 0.4.0"
status: Complete
prs: ["#81"]
created: 2026-12-25
target_bc: sdk
allows_dependencies: true
dependencies: []
governing_adrs:
  - ADR-0026
  - ADR-0020
  - ADR-0025
governing_prds:
  - PRD-0012
governing_stories:
  - US-0035
---

# TASK-0090: Extract Stateless Cookie BFF and Edge Viewer-Gate SDK into `identity-client` `0.4.0`

## Summary
Extract the Stateless Cookie BFF router, PKCE/state/CSRF/owner helpers, `@srmccray/platform-cdk` `viewerGate` HS256 site-cookie & SSM/KVS key-rotation tooling, and offline BFF/testing primitives into `packages/identity-client` as version `0.4.0`. `allows_dependencies: true` covers bumping `packages/identity-client/pyproject.toml` (`0.3.0` -> `0.4.0`) and refreshing the workspace `identity-client` entry in `uv.lock` via `uv lock --offline` with zero new or upgraded third-party dependencies (`ADR-0020`).

## Acceptance Criteria
```gherkin
Scenario: Complete OIDC PKCE login, refresh rotation, silent resume, CSRF protection, and owner allowlist via build_bff_router
  Given a FastAPI app mounting "build_bff_router" with "BFFConfig" and an optional "owner_emails" allowlist
  When a user completes "/login" and "/callback", accesses "/me", rotates tokens via "/refresh" or "/resume", and calls "/logout"
  Then HttpOnly access/refresh cookies and a double-submit CSRF cookie are set on valid sessions
  And non-allowlisted users or replayed refresh tokens are rejected with 403/401 and all session cookies cleared

Scenario: Mint, verify, reload, and rotate HS256 edge viewerGate site cookies without downtime
  Given a "SiteKeyRing" configured on "BFFConfig(site_cookie_name='site_session')"
  When a user authenticates and an operator runs "site_key_ops" commands ("init", "sync", "rotate", "retire", "revoke-all")
  Then the BFF mints compact HS256 tokens verifiable against "SiteKeyRing" without leaking identity claims
  And key rotation adds new keys to the edge store before activating them and removes retired keys from the primary store before deleting them from the edge

Scenario: Test BFF flows and FastAPI principal overrides offline with LocalIssuer and TestPrincipal
  Given an offline "LocalIssuer" with "issue_authorization_code" and "mock_transport" plus "TestPrincipal"
  When a test exchanges an authorization code with S256 PKCE, rotates the refresh token, or overrides a route with "create_test_principal_dependency"
  Then all flows complete deterministically with zero network access
  And replaying a consumed refresh token revokes the refresh token family
```

## Property Invariants
- `generate_pkce_pair`: `S256` challenge matches `BASE64URL(SHA256(verifier))` for arbitrary valid verifiers.
- `sanitize_return_to`: never returns an external URL, protocol-relative `//`, backslash `/\`, or control characters.
- `encode_signed_state` / `decode_signed_state`: round-trips valid state payloads and rejects tampered tokens, wrong signing keys, and expired timestamps.
- `SiteKeyRing` / `mint_site_token` / `verify_site_token`: `parse(dump())` round-trips, secrets never appear in `repr()`, and bit-flipped or expired tokens are always rejected.

## Mutation Testing Scope
- `packages/identity-client/src/identity_client/bff_session.py` (>=80% kill score under `mutmut`)
- `packages/identity-client/src/identity_client/site_gate.py` (>=80% kill score under `mutmut`)

## Definition of Done
1. `packages/identity-client` builds cleanly at `0.4.0` (`uv build --package identity-client`) with zero third-party dependency changes in `uv.lock`.
2. Unit, Hypothesis property, `pytest-bdd` (`US-0035`), `examples/reference-app/`, and full `identity-service` preflight checks pass.
3. Mutmut achieves >=80% kill score on `bff_session.py` and `site_gate.py` alongside existing mutated modules.
4. Diataxis SDK docs and READMEs are updated for `0.4.0` and build cleanly via `platform-ci build-docs`.
5. `uv run platform-ci release next-version` reports `identity-client-v0.4.0` (`minor`).

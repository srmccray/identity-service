---
id: 0086
title: Register the local-weather-web OIDC client manifest
status: Refined
dependencies:
- TASK-0036
- TASK-0075
governing_adrs:
- ADR-0013
governing_prds:
- PRD-0005
governing_stories:
- US-0016
target_bc: authn
---

# TASK-0086: Register the local-weather-web OIDC client manifest

## Summary
Add `config/clients.local-weather.json` declaring the public PKCE client `local-weather-web`:
- **Redirects:** `https://weather.stephenmccray.com/api/v1/auth/callback` plus the local Vite and API callbacks.
- **Scopes:** `openid profile email offline_access`.
- **Sign-in methods:** Google only (`allowed_auth_methods: ["google"]`).
- **Branding:** a weather accent colour.

Generalize the manifest tests so every `config/clients.*.json` loads through `scripts/seed_clients.py`, declares a unique `client_id`, uses HTTPS for every non-loopback redirect, and seeds idempotently.

## Problem Statement & Context
local-weather (weather.stephenmccray.com) signs its owner in through a Stateless Cookie BFF, the same pattern as movie-ranking-v2. Its TASK-0035 requires the client to be registered here first (upstream-first).

Owner-only access is enforced inside local-weather against its own SSM-held owner list. Service-wide `ALLOWED_EMAILS` stays untouched, so other clients are unaffected.

Seeding production is an owner action after merge. `seed_clients.py` only creates or updates, so it never touches other clients:

```bash
uv run python scripts/seed_clients.py --config config/clients.local-weather.json --dry-run
uv run python scripts/seed_clients.py --config config/clients.local-weather.json --apply
```

## Acceptance Criteria

```gherkin
Scenario: local-weather-web is seeded idempotently with Google-only sign-in
  Given the config/clients.local-weather.json manifest
  When seed_clients applies it twice against a fresh identity service
  Then the first run creates local-weather-web and the second reports it unchanged
  And GET /v1/oidc/clients/local-weather-web lists the production callback and allowed_auth_methods ["google"]
```

```gherkin
Scenario: Every client manifest is valid and safe
  Given every config/clients.*.json manifest
  When each is loaded through seed_clients.load_client_manifest
  Then client_ids are unique across manifests and every non-loopback redirect URI uses https
```

## Property Invariants
- Loading a manifest is idempotent: normalizing an already normalized entry yields the same entry.

## Mutation Testing Scope
- n/a: configuration and tests only; no `src/` change.

## Definition of Done
1. `uv run pytest` passes, including both scenarios through the public seed CLI functions and HTTP frontdoor (ADR-0003).
2. `uv run spec-ops health`, `uv lock --check`, `uv run platform-ci invariants --all` and `supply-chain` pass.
3. The integration guide lists the local-weather manifest beside movie-ranking's.

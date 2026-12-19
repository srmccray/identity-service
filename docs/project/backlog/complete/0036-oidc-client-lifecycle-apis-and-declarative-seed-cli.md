---
id: '0036'
title: OIDC Client Lifecycle APIs and Declarative Seed CLI
status: Complete
dependencies:
- TASK-0006
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0013
governing_prds:
- PRD-0005
governing_stories:
- US-0016
target_bc: authn
---

# TASK-0036: OIDC Client Lifecycle APIs and Declarative Seed CLI

## Summary
Extend `src/authn/router_oidc.py` and `src/authn/oidc_service.py` with admin-protected OIDC client lifecycle endpoints: `GET /v1/admin/clients`, `PATCH /v1/admin/clients/{client_id}`, and `DELETE /v1/admin/clients/{client_id}` (recording hash-chained audit events). Add an idempotent declarative CLI (`scripts/seed_clients.py` supporting `--config`, `--dry-run`, `--apply`) and a ready-to-use `movie-ranking` client manifest (localhost + `https://movies.stephenmccray.com` redirect URIs and branding) so downstream apps can be provisioned reproducibly before `movie-ranking` v2 exists.

## Definition of Done (Blackbox Frontdoor TDD)
1. `GET /v1/admin/clients`, `PATCH /v1/admin/clients/{client_id}`, and `DELETE /v1/admin/clients/{client_id}` require `X-Admin-Key`, validate redirect URIs/scopes/colors, and emit audit events on mutations.
2. `scripts/seed_clients.py` parses a JSON client manifest, previews diffs in `--dry-run` mode with zero mutations, and idempotently creates or updates clients in `--apply` mode (returning non-zero on validation errors).
3. Include a declarative manifest (`config/clients.movie-ranking.json` or equivalent) for `movie-ranking` v2 with local dev and `https://movies.stephenmccray.com` callback URIs.
4. Frontdoor pytest, Hypothesis, and BDD tests pass cleanly (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Manage OIDC clients via admin CRUD APIs and seed clients idempotently with scripts/seed_clients.py
  Given an authenticated operator with header "X-Admin-Key" and a client manifest JSON containing "movie-ranking"
  When the operator lists, updates, or deletes clients via "/v1/admin/clients" or runs "scripts/seed_clients.py" in "--dry-run" and "--apply" modes
  Then "--dry-run" previews planned creates and updates without mutating state
  And repeated "--apply" runs produce identical client state with audit events recorded and zero duplicate clients
```

## Hypothesis Invariant Properties
- Idempotency property: applying any valid client manifest twice produces the exact same client registry state and zero spurious updates on the second pass.
- Validation property: invalid redirect URI schemes or malformed accent colors are always rejected without partial mutation.

## Mutation Testing Scope
- Target client diff/planning and validation functions in `scripts/seed_clients.py` and `src/authn/oidc_service.py` for >=80% mutant kill score under `mutmut`.

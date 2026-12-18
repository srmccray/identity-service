---
id: '0014'
title: Scoped M2M Service Accounts, Rotatable API Keys, and Workspace Upstream OIDC Federation
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0006
  - TASK-0012
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0006
  - ADR-0012
  - ADR-0014
  - ADR-0015
governing_prds:
  - PRD-0002
governing_stories:
  - US-0009
target_bc: authn
---

# TASK-0014: Scoped M2M Service Accounts, Rotatable API Keys, and Workspace Upstream OIDC Federation

## Summary
Implement machine-to-machine and enterprise federation capabilities in `src/authn/`: service accounts supporting OAuth2 `grant_type=client_credentials` and prefix-tagged (`ids_live_...`), Argon2id/SHA-256-hashed rotatable API keys (`POST /v1/service-accounts/{id}/api-keys`) returning the secret once on `201 Created` with instant revocation, plus workspace-level upstream OIDC federation (`POST /v1/workspaces/{id}/federation/oidc`) mapping external enterprise IdP users into workspace memberships.

## Definition of Done (Blackbox Frontdoor TDD)
1. Service account API keys return the secret once at creation, store only prefix + cryptographic hash, restrict minted tokens to permitted `aud`/scopes, and fail immediately (`401 Unauthorized`) once revoked.
2. Workspace upstream OIDC federation validates upstream OIDC discovery/JWKS ID tokens and maps authenticated principals into the configured workspace role.
3. Verified via `pytest-bdd` scenarios for `US-0009` and Hypothesis scope-subset invariants (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Mint scoped M2M tokens and enforce immediate API key revocation
  Given a service account granted scope "movies:import"
  When an API key is created, exchanged for a scoped token, and then revoked
  Then requested scopes outside "movies:import" are rejected and post-revocation exchanges return 401 Unauthorized
```

## Hypothesis Invariant Properties
- `@given(...)`: Minted M2M token scopes are always a strict subset of the service account's granted scopes and never authenticate after revocation timestamp.

## Mutation Testing Scope
- `src/authn/` API key prefix/hash verifier, scope intersection logic, and upstream OIDC claim mapper (`>=80%` mutant kill target).

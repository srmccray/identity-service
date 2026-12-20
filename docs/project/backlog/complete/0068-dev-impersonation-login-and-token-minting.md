---
id: '0068'
title: Dev Impersonation Login and Token Minting
status: Complete
dependencies:
- TASK-0066
- TASK-0067
governing_adrs:
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0009
- ADR-0022
governing_prds:
- PRD-0009
governing_stories:
- US-0027
target_bc: devkit
---

# TASK-0068: Dev Impersonation Login and Token Minting

## Summary
Add local-only `/_dev/login-as` (portal session for a seeded user, then normal OIDC flow) and `dev.py token` (`--user`, `--workspace`, `--client`, `--scope`, `--ttl`, `--m2m`) signing with the dev keyring through the public token issuance path.

## Definition of Done (Blackbox Frontdoor TDD)
1. Minted tokens verify against local JWKS with workspace claims.
2. `login-as` is 404 outside local.
3. `uv run spec-ops health`, `uv run pytest`, and `uv lock --check` pass; every file stays below 400 lines.

## Acceptance Criteria

```gherkin
Scenario: Mint a workspace-scoped token
  Given a seeded owner and workspace
  When dev.py token --user owner --workspace household runs
  Then the JWT verifies with workspace role claims
```

## Hypothesis Invariant Properties
- Minted token claims == requested claims for any valid input; ttl never exceeds the configured cap.

## Mutation Testing Scope
- `src/devkit/tokens.py` (>= 80% mutant kill).

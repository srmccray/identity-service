---
id: '0073'
title: Configurable Upstream IdP Endpoints and Local Mock IdP
status: Complete
dependencies:
- TASK-0065
governing_adrs:
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0009
- ADR-0022
governing_prds:
- PRD-0009
governing_stories:
- US-0028
target_bc: authn
---

# TASK-0073: Configurable Upstream IdP Endpoints and Local Mock IdP

## Summary
Make Google auth/token/tokeninfo URLs settings (production defaults unchanged) and add a local-only mock IdP at `/_dev/upstream-idp` for offline Google and federation flows.

## Definition of Done (Blackbox Frontdoor TDD)
1. Production defaults are byte-identical to current constants.
2. Offline Google sign-in links/creates an account against the mock IdP.
3. `uv run spec-ops health`, `uv run pytest`, and `uv lock --check` pass; every file stays below 400 lines.

## Acceptance Criteria

```gherkin
Scenario: Offline Google sign-in
  Given upstream endpoints pointing at the mock IdP
  When a user starts Google sign-in
  Then a session is issued
```

## Hypothesis Invariant Properties
- Default settings always resolve to the production Google URLs.

## Mutation Testing Scope
- `src/authn/google_helpers.py` endpoint resolution (>= 80% mutant kill).

---
id: '0067'
title: Declarative Dev Seed with Idempotent Frontdoor Seeding
status: Complete
dependencies:
- TASK-0066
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

# TASK-0067: Declarative Dev Seed with Idempotent Frontdoor Seeding

## Summary
Add `config/dev-seed.json` and `dev.py seed`: users (owner, viewer, admin), a workspace with roles, OIDC clients via the existing client manifest format, an M2M account, and webhook subscribers. Apply only through public HTTP/ASGI APIs; generate passwords at seed time into `.local/seed-credentials.json`.

## Definition of Done (Blackbox Frontdoor TDD)
1. Seeding twice yields identical state.
2. Seeded client completes OIDC code + PKCE locally.
3. No credentials appear in git-tracked files.
4. `uv run spec-ops health`, `uv run pytest`, and `uv lock --check` pass; every file stays below 400 lines.

## Acceptance Criteria

```gherkin
Scenario: Seeding is idempotent
  Given config/dev-seed.json
  When dev.py seed runs twice
  Then users, workspace, clients and M2M account are identical
```

## Hypothesis Invariant Properties
- seed(seed(x)) == seed(x); seed-file parser round-trips and rejects unknown keys.

## Mutation Testing Scope
- `src/devkit/seed_model.py` (>= 80% mutant kill).

---
id: '0074'
title: Milestone 5 Diataxis Docs and BDD Capstone
status: Complete
dependencies:
- TASK-0065
- TASK-0066
- TASK-0067
- TASK-0068
- TASK-0069
- TASK-0070
- TASK-0071
- TASK-0072
- TASK-0073
governing_adrs:
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0009
- ADR-0022
governing_prds:
- PRD-0009
governing_stories:
- US-0026
- US-0027
- US-0028
- US-0029
- US-0030
target_bc: core
---

# TASK-0074: Milestone 5 Diataxis Docs and BDD Capstone

## Summary
Author the tutorial "Local sandbox in 5 minutes", how-to "Test a new system against local identity", reference for `scripts/dev.py` and `/_dev` routes, explanation "Environment tiers and promotion path"; update `docs/tutorials/01-getting-started.md` and `README.md`; add `tests/milestone5.feature` and `tests/test_bdd_milestone5.py`.

## Definition of Done (Blackbox Frontdoor TDD)
1. Milestone 5 BDD scenarios pass.
2. `uv run python scripts/build_docs.py` builds with zero broken links.
3. `uv run spec-ops health`, `uv run pytest`, and `uv lock --check` pass; every file stays below 400 lines.

## Acceptance Criteria

```gherkin
Scenario: Verify Milestone 5
  Given the sandbox, seed, mailbox, webhooks, SDK testing kit and guard
  When Milestone 5 BDD scenarios run
  Then all pass with complete docs traceability
```

## Hypothesis Invariant Properties
- Covered by property suites in TASK-0065 to TASK-0073.

## Mutation Testing Scope
- Documentation and BDD glue; excluded from `mutmut`.

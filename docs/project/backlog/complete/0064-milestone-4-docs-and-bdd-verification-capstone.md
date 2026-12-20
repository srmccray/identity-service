---
id: '0064'
title: Milestone 4 Docs and BDD Verification Capstone
status: Complete
dependencies:
- TASK-0060
- TASK-0061
- TASK-0062
- TASK-0063
governing_adrs:
- ADR-0002
- ADR-0006
- ADR-0007
- ADR-0019
- ADR-0021
governing_prds:
- PRD-0008
governing_stories:
- US-0024
- US-0025
target_bc: core
---

# TASK-0064: Milestone 4 Docs and BDD Verification Capstone

## Summary
Document Milestone 4 wiring/architecture updates and verify `US-0024`–`US-0025` end-to-end:
1. Update `docs/how-to/infra/index.md` and `docs/reference/infra/index.md` with `PreflightRoleArn` / `GitHubActionsPreflightRole`, optional `SES_SOURCE_EMAIL` / `ALERT_EMAIL` wiring, and `src/composition/` references (linking `PRD-0008`, `ADR-0021`, `US-0024`–`US-0025`).
2. Add executable BDD acceptance suite `tests/milestone4.feature` and `tests/test_bdd_milestone4.py` asserting read-only preflight role outputs, acyclic `src/composition/` structure, and `<320` line modularity targets.

## Definition of Done (Blackbox Frontdoor TDD)
1. `tests/milestone4.feature` scenarios pass cleanly via `uv run pytest`.
2. `uv run spec-ops health --security --architecture --modularity` exits `0` with 0 cycles, 0 Danger Zone files, 0 violations, 0 warnings, and 0 leaks.
3. `uv run python scripts/build_docs.py` builds cleanly with zero broken links.

## Acceptance Criteria

```gherkin
Scenario: Verify Milestone 4 operational wiring, architecture, and modularity invariants
  Given the updated CDK preflight role, src/composition/ root, decomposed modules, and Diataxis docs
  When Milestone 4 BDD scenarios and SpecOps health checks run
  Then every scenario passes with zero cycles, zero Danger Zone files, and complete docs traceability
```

## Hypothesis Invariant Properties
- Covered by Milestone 4 architecture/modularity assertions and existing property suites.

## Mutation Testing Scope
- Documentation and BDD glue code; excluded from `mutmut`.

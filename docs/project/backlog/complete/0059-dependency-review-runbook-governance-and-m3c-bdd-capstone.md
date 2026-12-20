---
id: '0059'
title: Dependency Review Runbook, AGENTS.md Policy, and Milestone 3c BDD Capstone
status: Complete
dependencies:
- TASK-0057
- TASK-0058
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0011
- ADR-0012
- ADR-0020
governing_prds:
- PRD-0007
governing_stories:
- US-0021
- US-0022
- US-0023
target_bc: core
---

# TASK-0059: Dependency Review Runbook, `AGENTS.md` Policy, and Milestone 3c BDD Capstone

## Summary
Codify the periodic human-reviewed dependency update process and verify Milestone 3c end-to-end:
1. Create Diataxis how-to runbook `docs/how-to/infra/dependency-review.md` covering the monthly human-reviewed refresh workflow, `>= 7 day` release-age cooldown (`--exclude-newer`), reviewing `uv.lock`/`infra/package-lock.json` diffs, updating SHA/digest pins, and emergency CVE exception handling; link it from `docs/how-to/infra/index.md` and `docs/reference/infra/index.md`.
2. Update `AGENTS.md` custom invariants to require locked versions, SHA/digest pinning, and periodic human-reviewed dependency updates (no automatic bot bumps).
3. Add executable BDD acceptance suite `tests/milestone3c.feature` and `tests/test_bdd_milestone3c.py` covering `US-0021`, `US-0022`, and `US-0023`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `docs/how-to/infra/dependency-review.md` builds cleanly via `scripts/build_docs.py` with zero broken links.
2. `AGENTS.md` documents locked-version and periodic human-reviewed update discipline inside custom invariants.
3. All scenarios in `tests/milestone3c.feature` pass cleanly via `uv run pytest`.
4. `uv run spec-ops health --security` and `uv run python scripts/ci_invariants.py --file-limits --numbering --registries --links --supply-chain` pass cleanly.

## Acceptance Criteria

```gherkin
Scenario: Document the periodic human-reviewed dependency update process in Diataxis docs and AGENTS.md
  Given "docs/how-to/infra/dependency-review.md", "AGENTS.md", and Milestone 3c BDD tests
  When governance docs and acceptance tests are inspected and executed
  Then locked versions, cooldown windows, lockfile diff review, and emergency CVE exceptions are documented
  And all Milestone 3c BDD scenarios pass cleanly
```

## Hypothesis Invariant Properties
- Covered by `tests/test_supply_chain_invariants.py` and `scripts/dependency_audit.py` property suites.

## Mutation Testing Scope
- Documentation and BDD glue code; excluded from `mutmut`.

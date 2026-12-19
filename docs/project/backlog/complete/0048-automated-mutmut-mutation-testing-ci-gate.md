---
id: '0048'
title: Automated mutmut Mutation Testing CI Gate
status: Complete
dependencies:
- TASK-0047
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0009
- ADR-0019
governing_prds:
- PRD-0006
governing_stories:
- US-0019
target_bc: core
---

# TASK-0048: Automated `mutmut` Mutation Testing CI Gate

## Summary
Operationalize ADR-0009's `>=80%` mutation kill score requirement by adding a lightweight runner/threshold evaluator script (`scripts/check_mutation_score.py`) and `.github/workflows/mutation.yml` (scheduled nightly + manual `workflow_dispatch` + optional PR mode on changed domain modules). Start with pure domain modules (`src/audit/domain.py`, `src/identity/domain.py`, `src/authz/domain.py`, `src/tenants/domain.py`, `src/authn/pkce.py`, `src/authn/totp.py`) and enforce `score >= 80.0%`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `scripts/check_mutation_score.py` parses `mutmut` results, prints a clear summary table, and exits non-zero when mutant kill score is below `--min-score` (default `80.0`).
2. `.github/workflows/mutation.yml` runs on a weekly/nightly schedule and `workflow_dispatch` without blocking unrelated docs PRs.
3. Unit and Hypothesis property tests verify score computation, zero-mutant handling, and boundary thresholds (`79.9` vs `80.0`).

## Acceptance Criteria

```gherkin
Scenario: Enforce automated mutmut mutation kill score >=80% on core domain modules via CI workflow
  Given the mutation testing workflow and target domain modules
  When mutation testing evaluates the target domain modules
  Then the gate reports the killed mutant ratio and fails if the score falls below 80 percent
```

## Hypothesis Invariant Properties
- Score formula invariant: `0.0 <= score <= 100.0` for all non-negative `(killed, survived, timeout)` counts, and threshold check passes iff `score >= min_score`.

## Mutation Testing Scope
- Target `scripts/check_mutation_score.py` and the configured core domain modules for >=80% mutant kill score.

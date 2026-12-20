---
id: '0060'
title: Dry-Run and Harden Scheduled Canary, Mutation, and Dependency-Audit Workflows
status: Complete
dependencies:
- TASK-0048
- TASK-0051
- TASK-0058
governing_adrs:
- ADR-0009
- ADR-0019
- ADR-0020
- ADR-0021
governing_prds:
- PRD-0008
governing_stories:
- US-0024
target_bc: infra
---

# TASK-0060: Dry-Run and Harden Scheduled Canary, Mutation, and Dependency-Audit Workflows

## Summary
Exercise all three scheduled GitHub Actions workflows live via `workflow_dispatch` on `main` and fix any issues before their first scheduled cron fires:
1. Trigger and verify `.github/workflows/canary.yml` against `https://auth.stephenmccray.com`.
2. Trigger and verify `.github/workflows/mutation.yml` (verifying `mutmut` output parsing and `>=80%` kill score threshold on core domain modules).
3. Trigger and verify `.github/workflows/dependency-audit.yml` (verifying `--supply-chain`, full runtime+dev `pip-audit`, `npm audit --audit-level=high`, and `scripts/dependency_audit.py --cooldown-days 7`).

## Definition of Done (Blackbox Frontdoor TDD)
1. `canary.yml`, `mutation.yml`, and `dependency-audit.yml` each complete with `conclusion: success` via `workflow_dispatch`.
2. Any workflow bug uncovered during dry-runs is fixed in a minimal scoped PR with matching contract tests.

## Acceptance Criteria

```gherkin
Scenario: All three scheduled workflows pass live workflow_dispatch dry-runs
  Given ".github/workflows/canary.yml", ".github/workflows/mutation.yml", and ".github/workflows/dependency-audit.yml"
  When each workflow is triggered manually via workflow_dispatch on "main"
  Then every scheduled workflow completes with conclusion "success"
```

## Hypothesis Invariant Properties
- Covered by `tests/test_mutation_gate.py`, `tests/test_dependency_audit.py`, and `tests/test_smoke_check.py`.

## Mutation Testing Scope
- Workflow execution and verification; excluded from `mutmut`.

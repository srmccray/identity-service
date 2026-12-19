---
id: '0022'
title: Workflow Concurrency, Path Filters, and main Branch Protection
status: Complete
dependencies:
- TASK-0019
- TASK-0020
- TASK-0021
governing_adrs:
- ADR-0002
- ADR-0004
- ADR-0006
- ADR-0011
- ADR-0017
governing_prds:
- PRD-0004
governing_stories:
- US-0012
target_bc: infra
---

# TASK-0022: Workflow Concurrency, Path Filters, and main Branch Protection

## Summary
Eliminate deploy races, CI filter blind spots, and unprotected merges to `main`:
1. Add a non-cancelling `concurrency` group (`group: deploy-identity-service`, `cancel-in-progress: false`) to `.github/workflows/deploy.yml` so overlapping pushes to `main` cannot race CDK, Alembic, and Lambda updates.
2. Expand `.github/workflows/ci.yml` `dorny/paths-filter` rules to cover `infra/**`, `portal/**`, `alembic/**`, and `.github/workflows/**`, and add `ruff` lint/format checks to CI.
3. Add `scripts/verify_branch_protection.py` (supporting `--check` and `--apply`) to inspect and configure `main` branch protection requiring CI quality and pre-deploy verification checks to pass before merge, with clear diagnostics when GitHub API permissions are absent.

## Definition of Done (Blackbox Frontdoor TDD)
1. `.github/workflows/deploy.yml` declares `concurrency` with `cancel-in-progress: false` for the deploy workflow/job.
2. `.github/workflows/ci.yml` triggers relevant checks on edits under `infra/**`, `portal/**`, `alembic/**`, and `.github/workflows/**` and runs `ruff check` / `ruff format --check` (when configured/available via locked deps or action).
3. `scripts/verify_branch_protection.py` validates required status checks against mocked/CLI GitHub API responses without printing tokens, and `main` branch protection is configured/documented.
4. `tests/` cover workflow YAML contracts and `verify_branch_protection.py` CLI behavior (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Serialize deployments with concurrency locks, widen CI path filters, and verify main branch protection
  Given ".github/workflows/deploy.yml", ".github/workflows/ci.yml", and "scripts/verify_branch_protection.py"
  When CI workflow configuration and branch protection checks are inspected
  Then "deploy.yml" defines a non-cancelling "concurrency" group for production rollouts
  And "ci.yml" triggers verification on "infra/**", "portal/**", "alembic/**", and ".github/workflows/**" changes including ruff checks
  And "scripts/verify_branch_protection.py" reports required status checks on "main" without mutating secrets
```

## Hypothesis Invariant Properties
- Path-filter matching and branch-protection policy evaluation helpers verify that missing any required status check always yields a failing exit status across randomized check subsets.

## Mutation Testing Scope
- `scripts/verify_branch_protection.py` policy evaluation logic targets >=80% mutant kill score under `mutmut`.

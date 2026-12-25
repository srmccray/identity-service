---
id: '0083'
title: "Consolidate duplicated platform-ci internal tests into thin consumer contract checks"
status: Complete
prs:
  - '#60'
created: 2026-12-24
target_bc: core
dependencies:
  - TASK-0076
  - TASK-0077
  - TASK-0080
governing_adrs:
  - ADR-0003
  - ADR-0023
  - ADR-0024
governing_prds:
  - PRD-0010
  - PRD-0011
governing_stories:
  - US-0032
  - US-0033
  - US-0034
---

# TASK-0083: Consolidate duplicated platform-ci internal tests into thin consumer contract checks

## Summary
Replace ~970 lines of unit and Hypothesis tests in `tests/` that import `platform_ci.*` internal Python helpers directly with a concise blackbox consumer contract suite exercising `identity-service`'s `[tool.platform_ci.*]` configuration, workflows, git-hook host isolation, and `scripts/export_openapi.py` through public CLI frontdoors.

## Problem Statement & Context
- During Milestone 6 (`TASK-0076`, `TASK-0077`), 11 test files (`test_aws_preflight.py`, `test_branch_protection.py`, `test_build_docs.py`, `test_ci_invariants.py`, `test_dependency_audit.py`, `test_git_hooks.py`, `test_lambda_smoke.py`, `test_mutation_gate.py`, `test_smoke_check.py`, `test_supply_chain_gates.py`, `test_supply_chain_invariants.py`) were rewired to import `platform_ci.scaffold`, `platform_ci.specops_guard`, and `platform_ci.supply_chain` internals directly.
- `srmccray/platform-ci` already owns full unit and Hypothesis coverage for those modules; duplicating internal unit tests in `identity-service` couples this repo to `platform_ci` internal function signatures across future SHA upgrades (and similarly `infra/tests/preflight-role-assertions.ts` duplicates factory-level IAM assertions now tested upstream in `platform-cdk`).

## Acceptance Criteria
```gherkin
Scenario: Consumer contract tests verify platform-ci CLI integration without importing private library internals
  Given duplicated unit tests for platform_ci internals are retired in favor of consumer CLI contract checks
  When Devon runs uv run pytest and node --test portal/tests/*.test.mjs infra/tests/stack.test.mjs
  Then identity-service verifies its pyproject.toml [tool.platform_ci.*] config, workflows, hook isolation, OpenAPI export, and BDD scenarios strictly through public frontdoors
```

## Generative Property Invariants & Mutation Testing Scope
- **Invariant**: Consumer contract tests invoke `platform-ci` exclusively via its public CLI entrypoint (`platform_ci.cli.main.main` / `uv run platform-ci`) with zero imports from internal `platform_ci.{scaffold,specops_guard,supply_chain,aws_preflight,invariants}` submodules.
- **Mutation Scope**: Core domain `[tool.mutmut]` targets in `pyproject.toml` remain untouched (`>=80%` kill score).

## Definition of Done
1. Redundant `tests/test_*.py` suites testing upstream `platform_ci.*` internals are consolidated into a thin `<400`-line consumer contract test module invoking public `platform-ci` CLI entrypoints (preserving the `TASK-0080` `GIT_DIR` isolation regression check and `scripts/export_openapi.py` contract tests).
2. All `pytest-bdd` user-story suites (`test_bdd_*.py`) and `infra/` CDK assertions continue to pass with zero private backdoor imports (`ADR-0003`).
3. Full preflight (`uv run spec-ops health`, `uv run ruff check`, `uv run mypy`, `uv run pytest`) passes cleanly.

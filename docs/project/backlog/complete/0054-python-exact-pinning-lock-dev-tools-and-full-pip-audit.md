---
id: '0054'
title: Python Exact Pinning, Locked Dev/CI Tools, and Full pip-audit
status: Complete
dependencies:
- TASK-0047
- TASK-0049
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
target_bc: core
---

# TASK-0054: Python Exact Pinning, Locked Dev/CI Tools, and Full `pip-audit`

## Summary
Eliminate unpinned `uvx` tool execution and `--no-dev` vulnerability audit blind spots:
1. Add `ruff`, `mypy`, and `pip-audit` to `[dependency-groups] dev` in `pyproject.toml`.
2. Tighten root app `pyproject.toml` dependency pins to exact versions (and bound major upper limits in `packages/identity-client/pyproject.toml`).
3. Regenerate `uv.lock` (**requires explicit human approval per ADR-0011**).
4. Replace all unpinned `uvx ruff`, `uvx mypy`, and `uvx pip-audit` calls in `.github/workflows/ci.yml`, `scripts/hooks/pre-commit`, `scripts/hooks/pre-push`, and `specops.toml` with `uv run ...`.
5. Expand `pip-audit` in `.github/workflows/ci.yml` to scan both runtime and dev dependency groups (remove `--no-dev`).
6. Update `tests/test_supply_chain_gates.py` to assert `uv run mypy` / `uv run pip-audit` and zero unpinned `uvx`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `ruff`, `mypy`, and `pip-audit` are declared in `[dependency-groups] dev` and locked in `uv.lock` (`uv lock --check` passes).
2. Zero unpinned `uvx` calls remain across workflows, git hooks, and `specops.toml`.
3. `pip-audit` audits both runtime and dev dependencies cleanly in CI.
4. `uv run pytest`, `uv run ruff check`, and `uv run mypy` pass cleanly.

## Acceptance Criteria

```gherkin
Scenario: Lock Python dependencies and dev/CI tools in uv.lock with zero unpinned uvx executions
  Given "pyproject.toml", "uv.lock", ".github/workflows/", "scripts/hooks/", and "specops.toml"
  When Python manifests and tool invocations are inspected
  Then "ruff", "mypy", and "pip-audit" are declared in "[dependency-groups] dev" and locked in "uv.lock"
  And workflows, git hooks, and "specops.toml" invoke "uv run" with zero unpinned "uvx" calls

Scenario: Audit both runtime and dev Python dependencies via pip-audit
  Given ".github/workflows/ci.yml" and "uv.lock"
  When the Python supply-chain audit step executes
  Then "pip-audit" scans both runtime and dev dependency groups without skipping dev tools
```

## Hypothesis Invariant Properties
- Config/TOML parser confirms zero unbounded `>=` specs in root runtime dependencies and zero bare `uvx` invocations in governed files.

## Mutation Testing Scope
- Manifest/workflow/hook contract changes verified via automated tests; excluded from `mutmut`.

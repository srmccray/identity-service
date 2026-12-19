---
id: '0047'
title: Strict mypy Static Type Checking Gate
status: Complete
dependencies:
- TASK-0023
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0004
- ADR-0006
- ADR-0011
- ADR-0019
governing_prds:
- PRD-0006
governing_stories:
- US-0019
target_bc: core
---

# TASK-0047: Strict `mypy` Static Type Checking Gate

## Summary
Configure `mypy` across `src/`, `packages/identity-client/src/`, and `scripts/` in `pyproject.toml`, fix any surfaced typing mismatches cleanly without runtime behavior changes, and wire `uvx mypy` (or approved dev-only `mypy`) into `.github/workflows/ci.yml`, `scripts/hooks/pre-push`, and `specops.toml` `preflight` so autonomous edits catch `None`, async, SQLAlchemy, and Pydantic type errors immediately.

## Definition of Done (Blackbox Frontdoor TDD)
1. `[tool.mypy]` configuration exists in `pyproject.toml` targeting Python `3.13` with strictness flags enabled cleanly.
2. `mypy` exits `0` across `src/`, `packages/identity-client/src/`, and `scripts/`.
3. `ci.yml`, `scripts/hooks/pre-push`, and `specops.toml` execute the type-checking gate automatically.
4. Full `pytest` and `ruff` pass with zero regressions (`<400` lines per modified file).

## Acceptance Criteria

```gherkin
Scenario: Enforce strict mypy static type checking across src/, packages/, and scripts/ in CI and local preflight
  Given mypy configuration in "pyproject.toml" and workflows under ".github/workflows/"
  When mypy executes across "src/", "packages/identity-client/src/", and "scripts/"
  Then static type checking exits with zero errors and runs automatically in "ci.yml" and "pre-push"
```

## Hypothesis Invariant Properties
- Existing domain/property test suites remain green after any type annotation refinements.

## Mutation Testing Scope
- Type annotations verified statically by `mypy`; runtime behavior unchanged and verified by existing `pytest` suites.

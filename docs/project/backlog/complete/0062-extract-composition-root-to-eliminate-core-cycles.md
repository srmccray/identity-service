---
id: '0062'
title: Extract Composition Root to Eliminate Core Bounded-Context Cycles
status: Complete
dependencies:
- TASK-0050
governing_adrs:
- ADR-0002
- ADR-0007
- ADR-0021
governing_prds:
- PRD-0008
governing_stories:
- US-0025
target_bc: core
---

# TASK-0062: Extract Composition Root to Eliminate Core Bounded-Context Cycles

## Summary
Eliminate all 5 `core <-> <bc>` cyclic dependencies reported by `uv run spec-ops health --architecture`:
1. Move `src/core/app.py`, `src/core/milestone2_wiring.py`, and `src/core/openapi_export.py` to `src/composition/` (with `src/composition/__init__.py`).
2. Register `composition` in `pyproject.toml` `[tool.hatch.build.targets.wheel].packages` (no `uv.lock` change required—verify with `uv lock --check`).
3. Update `lambda_handler.py`, `scripts/export_openapi.py`, `scripts/build_docs.py`, `tests/`, `README.md`, and docs referencing `core.app`, `core.milestone2_wiring`, or `core.openapi_export` to import from `composition.*`.
4. Wire `uv run spec-ops health --architecture` into `specops.toml` / `scripts/hooks/pre-push` so cycles cannot regress.

## Definition of Done (Blackbox Frontdoor TDD)
1. `uv run spec-ops health --architecture` exits `0` with **0 cycles** and **0 boundary violations**.
2. `uv run ruff check`, `uv run mypy`, `uv run pytest`, `scripts/export_openapi.py`, `scripts/build_docs.py`, and `lambda_smoke.py` (CI Docker build) all pass cleanly.
3. No `uv.lock` drift introduced (`uv lock --check` passes).

## Acceptance Criteria

```gherkin
Scenario: Extracting the FastAPI composition root into src/composition eliminates all core bounded-context cycles
  Given "src/composition/app.py", "src/composition/milestone2_wiring.py", and "src/composition/openapi_export.py"
  When "uv run spec-ops health --architecture" executes across the repository
  Then zero cyclic dependencies and zero forbidden cross-context imports are reported
  And Lambda, OpenAPI export, docs build, and all pytest suites pass cleanly
```

## Hypothesis Invariant Properties
- Covered by existing `tests/test_core_properties.py` running against `composition.app.create_app`.

## Mutation Testing Scope
- Pure wiring/move refactor verified via frontdoor pytest, OpenAPI determinism check, and `spec-ops health --architecture`.

---
id: '0023'
title: Local Git Hooks, Preflight Parity, and Ruff/ShellCheck Gates
status: Complete
dependencies:
- TASK-0020
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0004
- ADR-0005
- ADR-0011
- ADR-0012
- ADR-0017
governing_prds:
- PRD-0004
governing_stories:
- US-0013
target_bc: infra
---

# TASK-0023: Local Git Hooks, Preflight Parity, and Ruff/ShellCheck Gates

## Summary
Move local git hooks out of untracked `.git/hooks/` into version-controlled scripts installed via `scripts/install_hooks.sh` (or `core.hooksPath`), aligning local checks with CI and `specops.toml` `preflight`:
- `pre-commit`: keep backlog isolation, `uv lock --check`, anti-mock audit, secret scan, and `spec-ops health`, and add `ruff` lint/format checks plus `bash -n` (and `shellcheck` when installed) on staged shell scripts.
- `pre-push`: run `uv lock --check`, `uv run spec-ops health`, `uv run pytest`, `node --test portal/tests/portal.test.mjs infra/tests/stack.test.mjs`, and conditional `infra` `tsc --noEmit` + `cdk synth` when `infra/` files changed.
- Update `specops.toml` `preflight` (and reconcile the `make preflight` reference in `ADR-0004` or add a thin `Makefile` target if needed) so local and agent preflight match CI.

## Definition of Done (Blackbox Frontdoor TDD)
1. Version-controlled hook scripts and `scripts/install_hooks.sh` install cleanly into a fresh repo or temporary git repo without overwriting unrelated config unexpectedly.
2. `pre-commit` enforces `ruff`, `bash -n` (and `shellcheck` if present), backlog isolation, lockfile sync, anti-mock audit, secret scan, and SpecOps health.
3. `pre-push` executes `uv lock --check`, `pytest`, Node portal/infra tests, and conditional `infra` `tsc --noEmit` + `cdk synth`, matching `specops.toml` `preflight`.
4. Tests verify hook installation and failure behavior on bad shell syntax / oversized files / missing lockfile sync (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Install version-controlled pre-commit and pre-push hooks matching specops.toml preflight checks
  Given "scripts/install_hooks.sh" and "specops.toml"
  When a developer installs the repository hooks and triggers "pre-commit" or "pre-push"
  Then "pre-commit" runs ruff lint/format verification, shell syntax checks (and shellcheck when available), backlog isolation, lockfile check, anti-mock audit, secret scan, and SpecOps health
  And "pre-push" runs "uv lock --check", pytest, Node portal/infra tests, and conditional infra "tsc --noEmit" and "cdk synth" checks matching "specops.toml" preflight
```

## Hypothesis Invariant Properties
- Conditional change-detection logic (deciding when to trigger `infra` / shell / Python checks) tested against randomized file path sets ensuring no relevant change skips its gate.

## Mutation Testing Scope
- Shell hooks and installer verified via blackbox temp-repo tests (`tests/`); excluded from Python `mutmut` scope.

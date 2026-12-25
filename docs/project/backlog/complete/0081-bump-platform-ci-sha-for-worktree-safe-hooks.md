---
id: '0081'
title: "Bump platform-ci SHA for worktree-safe hooks and prune merged remote branches"
status: Complete
prs:
  - '#55'
  - '#57'
created: 2026-12-24
target_bc: infra
dependencies:
  - TASK-0076
  - TASK-0077
governing_adrs:
  - ADR-0020
  - ADR-0023
governing_prds:
  - PRD-0010
governing_stories:
  - US-0032
  - US-0033
---

# TASK-0081: Bump platform-ci SHA for worktree-safe hooks and prune merged remote branches

## Summary
Once `srmccray/platform-ci` lands and pushes `TASK-0021` (`spec-ops worktree finish`-compatible hooks) and `TASK-0022` (clearing inherited `GIT_DIR` and related git environment variables in generated hooks), bump `identity-service`'s 40-char `platform-ci` SHA across `pyproject.toml`, `uv.lock`, and `.github/workflows/*.yml`, reinstall local managed hooks, and delete the stale merged Milestone 5 branches remaining on `origin`.

## Problem Statement & Context
- `identity-service` currently pins `platform-ci` at `b2efc88ccc51e84ec4ea8f92c25a4ccdb97d3c6a`, which predates `platform-ci` `TASK-0021` (worktree integration commits) and `TASK-0022` (stripping inherited `GIT_*` variables inside generated `pre-commit` / `pre-push` hooks).
- Four merged Milestone 5 branches remain on `origin` (`feat/m5-p1-seed-tokens-mail-webhooks`, `feat/m5-p2-mock-idp-and-docs-capstone`, `feat/m5-sdk-offline-testing-kit`, `fix/m5-mutmut-devkit-properties`).
- Modifying `uv.lock` requires explicit human architectural approval per `ADR-0011` and `ADR-0020`.

## Acceptance Criteria
```gherkin
Scenario: Updated platform-ci SHA installs worktree-safe git hooks and passes supply-chain checks
  Given srmccray/platform-ci has merged TASK-0021 and TASK-0022 on main
  When pyproject.toml, uv.lock, and .github/workflows/*.yml are updated to the new 40-char platform-ci commit SHA
  And Devon runs uv run platform-ci hooks install --repo .
  Then uv run platform-ci hooks check --repo . and uv run platform-ci supply-chain pass with zero errors
  And the stale merged Milestone 5 branches are deleted from origin
```

## Generative Property Invariants & Mutation Testing Scope
- **Invariant**: Every `srmccray/platform-ci` reference across `pyproject.toml`, `uv.lock`, and `.github/workflows/*.yml` resolves to the identical 40-char lowercase hex commit SHA, and `--no-dev --no-emit-workspace` exports exclude `platform-ci`.
- **Mutation Scope**: n/a (CI/lockfile pin alignment).

## Definition of Done
1. `pyproject.toml` (`[tool.uv.sources].platform-ci`), `uv.lock` (with human approval), and all `.github/workflows/*.yml` `srmccray/platform-ci` references point to the new 40-char commit SHA.
2. `uv run platform-ci hooks install --repo .` and `uv run platform-ci hooks check --repo .` succeed and generated hooks clear inherited `GIT_*` variables.
3. The 4 stale merged Milestone 5 branches on `origin` are pruned, and all 3 required CI status checks pass.

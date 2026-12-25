---
id: '0082'
title: "Remove orphaned root Neon manifest, legacy zip bundler, and stale pre-commit config"
status: Complete
prs:
  - '#56'
created: 2026-12-24
target_bc: infra
dependencies:
  - TASK-0076
  - TASK-0078
governing_adrs:
  - ADR-0018
  - ADR-0020
  - ADR-0023
governing_prds:
  - PRD-0005
  - PRD-0007
  - PRD-0010
governing_stories:
  - US-0015
  - US-0021
  - US-0032
---

# TASK-0082: Remove orphaned root Neon manifest, legacy zip bundler, and stale pre-commit config

## Summary
Delete legacy and orphaned files left behind across earlier milestones: the unreferenced root `package.json` + `neon.ts` manifest, the retired Lambda zip bundler `scripts/package_lambda.sh`, and the superseded `.pre-commit-config.yaml`.

## Problem Statement & Context
- Root `package.json` declares floating `^` ranges (`"@neon/config": "^1.18.0"`, `"@neon/env": "^2.1.29"`) with no `package-lock.json` and no `.npmrc` (`ignore-scripts=true`), escaping `platform-ci supply-chain` only because `node_dirs = ["infra"]`. Neither `package.json` nor `neon.ts` is used now that local development runs against `compose.dev.yml`.
- Milestone 3 (`ADR-0018`, `TASK-0034`) replaced zip-based Lambda packaging with the multi-stage ARM64 `Dockerfile` and ECR, leaving `scripts/package_lambda.sh` (which invokes bare `pip install` and `--zip` smoke checks) unused in CI/prod and referenced only by historical Milestone 1b/1c Gherkin steps (`tests/go_live_infra.feature`, `tests/pre_deploy_guardrails.feature`) and `docs/reference/infra/index.md`.
- `.pre-commit-config.yaml` pins `astral-sh/ruff-pre-commit` to mutable tag `v0.9.10` (mismatched with `ruff==0.17.8` in `pyproject.toml`), while hooks are actually managed by `platform-ci hooks`.

## Acceptance Criteria
```gherkin
Scenario: Orphaned Node manifest, zip bundler, and pre-commit config are removed cleanly
  Given root package.json, neon.ts, scripts/package_lambda.sh, and .pre-commit-config.yaml are deleted
  And historical packaging BDD steps verify container-image prerequisites instead of scripts/package_lambda.sh
  When Devon runs uv run platform-ci invariants --all, uv run platform-ci supply-chain, and uv run pytest
  Then all supply-chain, invariant, and BDD acceptance checks pass with zero floating Node manifests in the repository
```

## Generative Property Invariants & Mutation Testing Scope
- **Invariant**: Zero `package.json` manifests outside `node_dirs = ["infra"]` and zero references to `scripts/package_lambda.sh` remain in active workflows, scripts, or tests.
- **Mutation Scope**: n/a (legacy artifact deletion and BDD packaging verification).

## Definition of Done
1. Root `package.json`, `neon.ts`, `.pre-commit-config.yaml`, and `scripts/package_lambda.sh` are removed, along with obsolete zip/Neon entries in `.gitignore` and `.dockerignore`.
2. `tests/go_live_infra.feature`, `tests/pre_deploy_guardrails.feature`, their step definitions, and any coupled user-story references verify container packaging (`Dockerfile` / `platform-ci lambda-smoke`) without invoking `scripts/package_lambda.sh`.
3. `uv run platform-ci invariants --all`, `uv run platform-ci supply-chain`, and `uv run pytest` pass cleanly.

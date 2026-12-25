---
id: '0089'
title: "Run pr-aws-preflight on every PR and keep auto-merge pin PRs up to date"
status: Complete
prs: ["#75"]
created: 2026-12-24
target_bc: infra
dependencies:
  - TASK-0088
governing_adrs:
  - ADR-0025
governing_prds:
  - PRD-0007
governing_stories:
  - US-0023
---

# TASK-0089: Run pr-aws-preflight on every PR and keep auto-merge pin PRs up to date

## Summary
Follow-up to ADR-0025 (platform-ci ADR-0016). `main` is now protected with strict required checks.

- Add `.github/workflows/update-pin-prs.yml`. On every push to `main` it calls platform-ci `reusable-update-pin-prs.yml` (platform-ci TASK-0032) with the platform App secrets. That runs **Update branch** on open auto-merge `platform-pins/*` PRs, so strict "up to date" protection no longer stalls them (identity-service #70 sat `BEHIND` until updated by hand).
- Give PR runs of `deploy.yml` their own per-PR concurrency group, cancelling superseded runs of the same PR. Pushes and dispatches keep the shared serialized deploy group. With one shared group, a queued run replaces the older pending one and cancels it, and a cancelled required check blocks the PR.
- After merge, add `deploy / pr-aws-preflight` to the required status checks on `main`. This is a repository setting, not a file.

## Acceptance Criteria
```gherkin
Scenario: A pin PR that fell behind main is updated and merges itself
  Given an open auto-merge platform-pins/<provider> PR and strict required checks on main
  When another PR merges into main
  Then update-pin-prs updates the pin PR branch with the platform App token, its checks re-run, and auto-merge completes

Scenario: Every PR reports the AWS preflight check
  Given a PR that changes only docs/
  When CI runs
  Then deploy / pr-aws-preflight reports success without running cdk diff, and a concurrent prod deploy never cancels it
```

## Property Invariants
- None. Workflow configuration only.

## Mutation Testing Scope
- None.

## Definition of Done
1. `update-pin-prs.yml` calls `srmccray/platform-ci/.github/workflows/reusable-update-pin-prs.yml` at the same 40-char SHA as every other platform-ci reference, and `uv run platform-ci supply-chain` passes.
2. `uv run platform-ci invariants --all`, `uv run platform-ci specops-guard --check-graph` and `uv run spec-ops health` pass.

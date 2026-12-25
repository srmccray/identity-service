---
id: '0091'
title: "Register srmccray/project-template in identity-client release consumers"
status: Complete
prs: ["#85"]
created: 2026-12-25
target_bc: infra
dependencies:
  - TASK-0090
governing_adrs:
  - ADR-0025
governing_prds:
  - PRD-0007
governing_stories:
  - US-0023
---

# TASK-0091: Register `srmccray/project-template` in `identity-client` release consumers

## Summary
Add `"srmccray/project-template"` to `[tool.platform_ci.release].consumers` in `pyproject.toml` so future `identity-client-v*` releases automatically open SHA-pin update PRs against `srmccray/project-template`.

## Acceptance Criteria
```gherkin
Scenario: identity-client release dispatch includes srmccray/project-template
  Given srmccray/project-template consumes identity-client by immutable SHA
  When pyproject.toml [tool.platform_ci.release].consumers is read
  Then srmccray/project-template is listed alongside existing first-party consumers
```

## Property Invariants
- None. Configuration-only change.

## Mutation Testing Scope
- None.

## Definition of Done
1. `pyproject.toml` includes `"srmccray/project-template"` in `[tool.platform_ci.release].consumers`.
2. `uv run spec-ops health`, `uv run platform-ci invariants --all`, and `uv run platform-ci specops-guard --check-graph` pass.

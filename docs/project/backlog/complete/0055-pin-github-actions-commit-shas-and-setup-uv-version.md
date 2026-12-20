---
id: '0055'
title: Pin GitHub Actions Commit SHAs and Exact setup-uv Version
status: Complete
dependencies:
- TASK-0049
- TASK-0051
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
- US-0022
target_bc: infra
---

# TASK-0055: Pin GitHub Actions Commit SHAs and Exact `setup-uv` Version

## Summary
Eliminate mutable Action tags and floating `uv` downloads across all workflows:
1. Pin every third-party `uses:` reference in `.github/workflows/*.yml` to its full 40-character commit SHA with a trailing version comment (e.g., `# v7.0.0`).
2. Replace every `version: "latest"` in `astral-sh/setup-uv` with an exact pinned semver release.
3. Verify least-privilege `permissions:` remain explicit in every workflow file.

## Definition of Done (Blackbox Frontdoor TDD)
1. Every `uses:` entry across `ci.yml`, `deploy.yml`, `deploy-pages.yml`, `mutation.yml`, and `canary.yml` references a 40-char lowercase hex commit SHA.
2. Zero workflows specify `version: "latest"` for `setup-uv` or any other installer action.
3. All workflows pass cleanly on GitHub Actions.

## Acceptance Criteria

```gherkin
Scenario: Pin every GitHub Actions uses reference to a 40-char commit SHA with exact setup-uv version
  Given all workflow files under ".github/workflows/"
  When every "uses:" entry and "setup-uv" configuration is parsed
  Then every third-party action is pinned to a 40-character hexadecimal commit SHA
  And zero workflows configure "version: \"latest\""
```

## Hypothesis Invariant Properties
- Action-reference parser rejects branch names, major tags (`@v7`), and semver tags (`@v10.4.2`) while accepting valid 40-char hex SHAs.

## Mutation Testing Scope
- Workflow YAML updates verified via contract tests and CI execution; excluded from `mutmut`.

---
id: '0087'
title: "Adopt tagged first-party releases and auto-merged pin bumps"
status: Complete
prs: ["#68"]
created: 2026-12-24
target_bc: infra
allows_dependencies: true
dependencies: []
governing_adrs:
  - ADR-0025
  - ADR-0020
  - ADR-0023
governing_prds:
  - PRD-0007
governing_stories:
  - US-0023
---

# TASK-0087: Adopt tagged first-party releases and auto-merged pin bumps

## Summary
Adopt platform-ci ADR-0016 per ADR-0025. `allows_dependencies: true` covers the `platform-ci` pin bump in `pyproject.toml`/`uv.lock` and the new `[tool.platform_ci.*]` keys. No third-party packages change.

Changes:
- `pyproject.toml`: `first_party_owners` and `[tool.platform_ci.release]`, plus the `platform-ci` source pin
- `uv.lock`
- every `srmccray/platform-ci` `uses:` pin (`@ca804c4… # v0.1.0`)
- `.github/workflows/bump-pins.yml`
- `.github/workflows/release.yml`

Out of band: enable "Allow auto-merge" in the repository settings. The App secrets are already set.

## Acceptance Criteria
```gherkin
Scenario: A first-party release arrives as a gated pin-bump PR
  Given this repository pins srmccray/platform-ci at v0.1.0 with first_party_owners = ["srmccray"] and bump-pins.yml
  When a provider dispatches first-party-release with a new tag and SHA
  Then reusable-bump-pins.yml opens platform-pins/<provider> changing only srmccray SHA pins, tag comments and lockfiles
  And `uv run platform-ci specops-guard --verify-pr` passes without a SpecOps-Task trailer
```

```gherkin
Scenario: A green main is tagged and announced
  Given release.yml calls reusable-release.yml on the CI workflow's successful push runs
  When `uv run platform-ci release next-version --json` reports a release
  Then the tag and GitHub release are published and each configured consumer receives first-party-release
```

## Property Invariants
- Covered upstream: `bump_text` idempotence and gate-cleanliness are Hypothesis-tested in platform-ci (TASK-0029). This task adds configuration only.

## Mutation Testing Scope
- None. No domain code changes.

## Definition of Done
1. Repository preflight passes: `uv lock --check`, `uv run pytest`, `uv run platform-ci invariants --all`, `uv run platform-ci supply-chain`, `uv run platform-ci specops-guard --check-graph`.
2. Locally, `uv run platform-ci bump-pins` for a sample release yields a diff that `specops-guard --verify-pr` accepts without a trailer.

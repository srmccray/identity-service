---
id: '0025'
title: SpecOps Registry and Link Integrity CI Checks and PRD Link Repair
status: Complete
dependencies:
- TASK-0022
governing_adrs:
- ADR-0001
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0009
- ADR-0017
governing_prds:
- PRD-0004
governing_stories:
- US-0014
target_bc: core
---

# TASK-0025: SpecOps Registry and Link Integrity CI Checks and PRD Link Repair

## Summary
Extend `scripts/ci_invariants.py` (and wire it into `.github/workflows/ci.yml`) to enforce SpecOps portfolio integrity automatically:
1. Verify every ADR, PRD, and User Story markdown file under `docs/project/` is listed in its corresponding `REGISTRY.md`.
2. Verify all relative Markdown links inside `docs/project/` resolve to existing files on disk (catching moved-PRD drift like `product/accepted/prd-0001-...` vs. `product/shipped/prd-0001-...`).
3. Repair the stale `PRD-0001` links in `US-0001` through `US-0006` so they point to `../../product/shipped/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `scripts/ci_invariants.py` supports `--registries` and `--links` flags (included in default all-checks mode) and reports actionable file/line errors on violations.
2. `.github/workflows/ci.yml` executes the registry and link integrity checks whenever `docs/project/**` changes.
3. Stale `PRD-0001` relative links in `US-0001`–`US-0006` are updated to `../../product/shipped/...`, and the full repository passes with zero missing registry rows and zero broken links.
4. `tests/test_ci_invariants.py` (plus Hypothesis link/registry tests) verify both passing and failing synthetic repos (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Enforce REGISTRY.md completeness and zero broken relative Markdown links under docs/project/ in CI
  Given the standalone invariant checker in "scripts/ci_invariants.py" and project docs under "docs/project/"
  When CI executes registry completeness and link integrity checks across ADRs, PRDs, user stories, and backlog tasks
  Then missing registry entries and broken relative Markdown links (including stale "product/accepted/prd-0001" links) fail with non-zero exit status
  And the repository passes with zero missing registry rows and zero broken links once repaired
```

## Hypothesis Invariant Properties
- Markdown link extraction and registry membership checks ignore external URLs (`http://`, `https://`), anchor-only links (`#...`), and fenced code blocks while detecting any broken relative `.md` target across generated markdown snippets.

## Mutation Testing Scope
- `scripts/ci_invariants.py` registry and link verification functions target >=80% mutant kill score under `mutmut`.

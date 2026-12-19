---
id: '0035'
title: GitHub Actions Node 24 Upgrades, Full Portal Tests, and GitHub Pages Docs
status: Complete
dependencies:
- TASK-0034
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0004
- ADR-0006
- ADR-0011
- ADR-0017
- ADR-0018
governing_prds:
- PRD-0005
governing_stories:
- US-0015
target_bc: infra
---

# TASK-0035: GitHub Actions Node 24 Upgrades, Full Portal Tests, and GitHub Pages Docs

## Summary
Upgrade GitHub Actions references across `.github/workflows/ci.yml`, `.github/workflows/deploy.yml`, and `.github/workflows/deploy-pages.yml` to Node 24-compatible major versions. Close the Portal CI gap by running all `portal/tests/*.test.mjs` suites (including `portal_m2.test.mjs`) in `ci.yml`, `deploy.yml`, and `scripts/hooks/pre-push`. Replace the skipped `spec-ops` check in `deploy-pages.yml` with a self-contained repository docs build script (`scripts/build_docs.py`) rendering Diataxis docs under `docs/` plus `openapi.json` into `site/` (a lightweight dev-only Python markdown package is approved per ADR-0011 if needed).

## Definition of Done (Blackbox Frontdoor TDD)
1. All GitHub Actions workflow steps in `ci.yml`, `deploy.yml`, and `deploy-pages.yml` use Node 24-compatible action versions.
2. `ci.yml`, `deploy.yml`, and `scripts/hooks/pre-push` execute all test files under `portal/tests/` (dynamically globbing or explicitly listing every `.test.mjs`).
3. `scripts/build_docs.py` builds static HTML Diataxis documentation and copies `openapi.json` into `site/` cleanly without requiring `spec-ops` CLI on the runner, and `deploy-pages.yml` uploads and deploys `site/`.
4. Unit, property, and BDD tests verify workflow invariants and generated docs output (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Run Node 24-compatible GitHub Actions workflows and execute all portal Node test suites across CI, deploy, and pre-push
  Given ".github/workflows/ci.yml", ".github/workflows/deploy.yml", ".github/workflows/deploy-pages.yml", and "scripts/hooks/pre-push"
  When workflow definitions and hook scripts are validated
  Then all GitHub Actions references use Node 24-compatible major versions
  And all Portal Node test files under "portal/tests/" execute in CI, deploy verification, and local pre-push

Scenario: Build Diataxis static docs and OpenAPI reference for GitHub Pages without requiring spec-ops CLI on the runner
  Given the repository documentation under "docs/" and the self-contained docs build script
  When the GitHub Pages build executes on a runner without a pre-installed "spec-ops" binary
  Then the static site output directory contains rendered HTML pages for Diataxis guides and "openapi.json"
  And ".github/workflows/deploy-pages.yml" uploads and publishes the built site cleanly
```

## Hypothesis Invariant Properties
- Property tests validate internal Markdown link rewriting and HTML escaping invariants in `scripts/build_docs.py` across randomized headings, relative paths, and special characters.

## Mutation Testing Scope
- Target `scripts/build_docs.py` helper functions for >=80% mutant kill score under `mutmut`.

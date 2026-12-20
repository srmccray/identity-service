---
id: '0053'
title: Node/CDK Exact Pinning, Lockfile, npm ci --ignore-scripts, and npm audit
status: Complete
dependencies:
- TASK-0049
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
- US-0021
target_bc: infra
---

# TASK-0053: Node/CDK Exact Pinning, Lockfile, `npm ci --ignore-scripts`, and `npm audit`

## Summary
Eliminate floating `^` ranges, missing lockfile, and `postinstall` script execution in `infra/`:
1. Replace all `^`/`~` version ranges in `infra/package.json` with exact pinned versions.
2. Add `infra/.npmrc` enforcing `ignore-scripts=true`, `save-exact=true`, and `package-lock=true`.
3. Generate and commit `infra/package-lock.json` (**requires explicit human approval per ADR-0011**).
4. Replace `npm install --no-package-lock` with `npm ci --ignore-scripts` in `.github/workflows/ci.yml`, `.github/workflows/deploy.yml`, and Diataxis infra docs.
5. Add `npm audit --audit-level=high` in `.github/workflows/ci.yml` and enforce `infra/package-lock.json` integrity checks in `scripts/hooks/pre-commit` and `scripts/hooks/pre-push`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `infra/package.json` has zero `^`/`~`/`*` ranges and `infra/package-lock.json` is committed with human approval.
2. `infra/.npmrc` sets `ignore-scripts=true`, `save-exact=true`, and `package-lock=true`.
3. CI/deploy workflows execute `npm ci --ignore-scripts` and `npm audit --audit-level=high` cleanly.
4. `infra` typecheck, CDK assertions, and `cdk synth` pass cleanly.

## Acceptance Criteria

```gherkin
Scenario: Enforce exact Node/CDK versions, committed package-lock.json, ignore-scripts, npm ci, and npm audit
  Given "infra/package.json", "infra/package-lock.json", and "infra/.npmrc"
  When Node/CDK manifests and CI workflows are inspected
  Then "infra/package.json" specifies exact versions with zero caret or tilde ranges
  And "infra/.npmrc" sets "ignore-scripts=true", "save-exact=true", and "package-lock=true"
  And CI and deploy workflows run "npm ci --ignore-scripts" and "npm audit --audit-level=high"
```

## Hypothesis Invariant Properties
- Semver pin parser asserts zero range prefixes (`^`, `~`, `>=`, `*`) across all `dependencies` and `devDependencies` entries.

## Mutation Testing Scope
- Config/manifest/workflow hardening verified via automated contract tests; excluded from `mutmut`.

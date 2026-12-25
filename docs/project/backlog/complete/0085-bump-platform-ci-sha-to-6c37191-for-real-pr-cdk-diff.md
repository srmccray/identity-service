---
id: '0085'
title: "Bump platform-ci SHA to 6c37191 for a real PR cdk diff gate"
status: Complete
prs: ["#59"]
created: 2026-12-24
target_bc: infra
dependencies:
  - TASK-0081
governing_adrs:
  - ADR-0020
  - ADR-0023
governing_prds:
  - PRD-0010
governing_stories:
  - US-0032
  - US-0033
---

# TASK-0085: Bump platform-ci SHA to 6c37191 for a real PR cdk diff gate

## Summary
`identity-service` pins `platform-ci` at `797c87968f240e4f8a393cfeb2e69fcae67f8e3e` (TASK-0081, #55). Upstream `6c37191d2ca2713d7c76039082b2ca6077a15c7a` adds:

- **TASK-0024 (`0b63bba`)**: the `pr-aws-preflight` job of `reusable-deploy-serverless.yml` ran `npx --prefix infra cdk diff` from the repo root. cdk failed with `--app is required`, `|| true` hid it, and `--fail-on-replacement` scanned an empty file. The PR replacement gate has never checked anything since the cutover. It now runs `cdk diff` inside `infra-dir`, fails on a cdk error, and `aws-preflight` rejects a diff with no `Stack <name>` section (`cdk-diff-missing`).
- **TASK-0025 (`04cb577`)**: the managed `pre-commit` hook runs `specops-guard --check-graph --no-require-prs`, so `spec-ops worktree finish` integration commits pass. CI still requires `prs:`.
- **TASK-0023 (`6907524`)**: `bootstrap` merges the consumer's CUSTOM INVARIANTS block and stops scaffolding `scripts/hooks/*`.

Bump the SHA across `pyproject.toml` (`[tool.uv.sources].platform-ci`), `uv.lock` (approved by the repository owner for this task), and every `.github/workflows/*.yml` reference. Reinstall managed hooks. Confirm that the PR `deploy / pr-aws-preflight` log shows a real `Stack IdentityServiceStack` section with zero replacements.

## Acceptance Criteria
```gherkin
Scenario: platform-ci 6c37191 runs a real PR cdk diff with zero replacements
  Given srmccray/platform-ci main contains TASK-0023, TASK-0024 and TASK-0025 at 6c37191d2ca2713d7c76039082b2ca6077a15c7a
  When pyproject.toml, uv.lock and .github/workflows/*.yml are updated to that 40-char SHA
  And Devon runs uv run platform-ci hooks install --repo .
  Then uv run platform-ci hooks --check and uv run platform-ci supply-chain pass with zero errors
  And the PR deploy / pr-aws-preflight log contains a "Stack IdentityServiceStack" section and reports no cdk-diff-missing or replacement findings
```

## Generative Property Invariants & Mutation Testing Scope
- **Invariant**: every `srmccray/platform-ci` reference across `pyproject.toml`, `uv.lock` and `.github/workflows/*.yml` resolves to the identical 40-char lowercase hex commit SHA.
- **Mutation Scope**: n/a (CI/lockfile pin alignment). `check_cdk_diff_present` is covered by platform-ci's mutation scope.

## Definition of Done
1. All `srmccray/platform-ci` references point to `6c37191d2ca2713d7c76039082b2ca6077a15c7a`; `uv lock --check` passes.
2. `uv run platform-ci hooks --check` and `uv run platform-ci supply-chain` succeed, and the full local preflight passes.
3. All 3 required CI status checks pass, and `deploy / pr-aws-preflight` shows a real diff with zero replacements.

## Outcome
The reusable `paths-filter` matches only `infra/**`, so a workflow-only pin bump skips the PR diff steps. The cdk diff criterion was verified locally with the 6c37191 step against the live stack: a real `Stack IdentityServiceStack` section, only Lambda version/image changes from the local image hash, and `aws-preflight` OK (#59 description). platform-ci TASK-0026 proposes running the preflight on caller workflow changes. After merge, main Deploy and CI succeeded on `4c91435`, and `smoke-check --check-db --check-oidc` passed (healthz, SPA, JWKS, OIDC discovery all 200).

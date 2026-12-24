---
id: '0076'
title: "Migrate CI guardrails, git hooks, and ci.yml onto SHA-pinned platform-ci"
status: Complete
prs:
  - 43
created: 2026-12-23
target_bc: core
dependencies: []
governing_adrs:
  - ADR-0017
  - ADR-0020
  - ADR-0023
governing_prds:
  - PRD-0010
governing_stories:
  - US-0032
---

# TASK-0076: Migrate CI guardrails, git hooks, and ci.yml onto SHA-pinned platform-ci

## Summary
Adopt `srmccray/platform-ci` (`b2efc88ccc51e84ec4ea8f92c25a4ccdb97d3c6a`) as a dev-only dependency in `identity-service` and switch `ci.yml`, git hooks, and guardrail tests to `platform-ci` public frontdoors (`<400` lines/file):

1. **Dev-Only SHA Pinning & `[tool.platform_ci.*]` Config (`pyproject.toml`, `uv.lock`)**:
   - Add `"platform-ci"` only to `[dependency-groups] dev` with `[tool.uv.sources]` 40-char SHA `rev`.
   - Configure `[tool.platform_ci.{invariants,supply_chain,specops_guard,aws,branch_protection}]` matching `identity-service`.
   - Verify `uv export --frozen --no-dev --no-editable --no-emit-workspace` excludes `platform-ci`.
2. **CI Workflow & Hooks Cutover (`.github/workflows/ci.yml`, `specops.toml`, `.pre-commit-config.yaml`, `scripts/package_lambda.sh`)**:
   - Switch `ci.yml` to `srmccray/platform-ci/actions/{setup-toolchain,verify-cdk}@<sha>` and `uv run platform-ci {invariants --all,supply-chain,specops-guard}`.
   - Install shared hooks via `uv run platform-ci hooks install --repo .` and retire `scripts/{ci_invariants,supply_chain_invariants,dependency_audit,verify_branch_protection,lambda_smoke}.py`, `scripts/install_hooks.sh`, and `scripts/hooks/*`.
   - Update guardrail/hook tests to exercise `platform_ci.*` public frontdoors.

## Definition of Done
1. `platform-ci` is pinned by 40-char SHA in dev-only dependencies and absent from `--no-dev --no-emit-workspace` exports.
2. All local preflight checks (`ruff`, `mypy`, `pytest`, `platform-ci`, `portal`, `infra`) and all 3 required GitHub branch-protection checks pass.

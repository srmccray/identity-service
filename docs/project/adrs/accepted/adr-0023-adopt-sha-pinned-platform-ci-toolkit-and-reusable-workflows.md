---
id: ADR-0023
title: "Adopt SHA-Pinned platform-ci Toolkit and Reusable Workflows"
status: Accepted
domain: "CI/CD & Supply Chain"
date: '2026-12-23'
---

# ADR-0023: Adopt SHA-Pinned platform-ci Toolkit and Reusable Workflows

## Status
Accepted

## Context
`identity-service` maintained local copies of CI invariant checks, supply-chain validators, mutation score gates, branch-protection verifiers, AWS IAM preflight simulators, HTTP OIDC/JWKS smoke checkers, Diataxis docs builders, git hooks, and full workflow definitions alongside `movie-ranking-v2`.

## Decision
1. **Dev-Only SHA-Pinned `platform-ci` CLI**: Add `platform-ci` exclusively to `[dependency-groups] dev` and pin it in `[tool.uv.sources]` by immutable 40-char commit `rev`, keeping `[project].dependencies`, `packages/identity-client`, and `uv export --no-dev --no-emit-workspace` completely free of `platform-ci`.
2. **Configuration-Driven Invariants in `pyproject.toml`**: Declare `identity-service` source roots, 8-BC DAG rules, `portal/assets` CSS limits, `infra/` Node pinning, `portal/**/*.html` zero-CDN checks, AWS coordinates, and the 3 required branch-protection checks under `[tool.platform_ci.*]`.
3. **Preserve Required Checks & Reusable Workflows**: Relocate `"Test & SpecOps Gate"` and `"PostgreSQL Alembic Migration Gate"` into `ci.yml` alongside `"SpecOps Invariant & Health Check"`, and migrate `deploy.yml`, `canary.yml`, `deploy-pages.yml`, `mutation.yml`, and `dependency-audit.yml` to thin callers of `srmccray/platform-ci/.github/workflows/reusable-*.yml@<40-char-sha>`.

## Consequences
- Eliminates duplicated CI/CD guardrail scripts and workflow boilerplate while preserving OIDC/JWKS verification and all branch-protection gates.

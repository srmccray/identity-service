---
id: '0045'
title: Path-Scoped Deploy and GitHub Pages Workflows
status: Complete
dependencies:
- TASK-0035
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0017
- ADR-0018
- ADR-0019
governing_prds:
- PRD-0006
governing_stories:
- US-0018
target_bc: infra
---

# TASK-0045: Path-Scoped Deploy and GitHub Pages Workflows

## Summary
Add `dorny/paths-filter@v4` scoping inside `.github/workflows/deploy.yml` and `.github/workflows/deploy-pages.yml` so docs-only merges (e.g., backlog transitions in `docs/project/**`) skip AWS production deployments entirely, preserving the 10-image ECR retention history and eliminating unnecessary churn. Run `cdk deploy` only on `infra/**`, Alembic on `alembic/**`, S3 sync on `portal/**`, and Docker/ECR/Lambda rollout on `src/**`, `packages/**`, `Dockerfile`, `lambda_handler.py`, or `uv.lock`, while keeping `workflow_dispatch` as a full-deploy override.

## Definition of Done (Blackbox Frontdoor TDD)
1. `.github/workflows/deploy.yml` runs selective stages via `paths-filter@v4` on `push` to `main` and skips AWS deploy completely on docs-only merges.
2. `workflow_dispatch` executes all deploy stages unconditionally.
3. `.github/workflows/deploy-pages.yml` triggers only on `docs/**`, `src/**` (OpenAPI), `scripts/build_docs.py`, or `workflow_dispatch`.
4. Workflow contract tests verify path filters, stage conditions, and `workflow_dispatch` behavior (`<400` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Scope deploy.yml and deploy-pages.yml by changed paths so docs-only merges skip AWS rollouts
  Given ".github/workflows/deploy.yml" and ".github/workflows/deploy-pages.yml"
  When a pull request modifying only "docs/project/**" merges to "main"
  Then "deploy.yml" skips CDK deploy, Alembic, S3 sync, ECR push, and CloudFront invalidation
  And "workflow_dispatch" remains able to trigger a full end-to-end deployment
```

## Hypothesis Invariant Properties
- Pure path-matching assertions ensure every runtime directory (`src/`, `packages/`, `infra/`, `portal/`, `alembic/`, `Dockerfile`) maps to its required deploy stage while `docs/project/` maps to none.

## Mutation Testing Scope
- YAML workflow definitions verified via Python contract tests; excluded from `mutmut`.

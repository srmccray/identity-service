---
id: '0077'
title: "Migrate deploy, canary, pages, mutation, and dependency-audit workflows to platform-ci"
status: Complete
prs:
  - 44
  - 45
created: 2026-12-23
target_bc: infra
dependencies:
  - TASK-0076
governing_adrs:
  - ADR-0018
  - ADR-0019
  - ADR-0021
  - ADR-0023
governing_prds:
  - PRD-0010
governing_stories:
  - US-0033
---

# TASK-0077: Migrate deploy, canary, pages, mutation, and dependency-audit workflows to platform-ci

## Summary
Relocate `"Test & SpecOps Gate"` and `"PostgreSQL Alembic Migration Gate"` into `.github/workflows/ci.yml`, replace `.github/workflows/{deploy,canary,deploy-pages,mutation,dependency-audit}.yml` with thin SHA-pinned callers to `srmccray/platform-ci` (`b2efc88ccc51e84ec4ea8f92c25a4ccdb97d3c6a`), retire remaining extracted scripts (`scripts/{simulate_deploy_iam,smoke_check,build_docs,check_mutation_score}.py`), update tests and Diataxis docs, and verify live production deploy and OIDC/JWKS/DB smoke checks (`<400` lines/file).

## Definition of Done
1. All 3 required branch-protection checks run cleanly in `ci.yml`, operational workflows delegate to SHA-pinned `srmccray/platform-ci` reusable workflows, and zero retired local CI scripts remain.
2. Live `deploy.yml`, `canary.yml`, and `uv run platform-ci smoke-check --base-url https://auth.stephenmccray.com --check-db --check-oidc` pass cleanly.

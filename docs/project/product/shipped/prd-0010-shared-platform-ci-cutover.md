---
id: '0010'
title: Shared Platform CI Cutover
status: Shipped
created: 2026-12-23
target_persona: "Sam, Devon"
component: infra
---

# PRD-0010 — Shared Platform CI Cutover

## Who this is for

- **Sam (Supply-Chain Steward)**: Enforces 40-char SHA pinning, UV workspace zero-runtime-bloat (`--no-dev --no-emit-workspace`), and read-only dependency cooldown audits via `platform-ci`.
- **Devon (Serverless Platform Operator)**: Operates `auth.stephenmccray.com` via thin reusable workflows with zero-build `portal/` S3 sync, ARM64 container OIDC smoke tests, live alias rollback, and all 3 required branch-protection checks intact.

## What the person cannot do today

- `identity-service` duplicates ~2,500 lines of local CI/CD scripts and workflow YAML already extracted into `srmccray/platform-ci` and verified on `movie-ranking-v2`.

## What good looks like

1. `platform-ci` is pinned by 40-char commit SHA in `[dependency-groups] dev` only, with `[tool.platform_ci.*]` driving all invariants.
2. `ci.yml` hosts all 3 required branch-protection checks (`SpecOps Invariant & Health Check`, `Test & SpecOps Gate`, `PostgreSQL Alembic Migration Gate`).
3. `deploy.yml`, `canary.yml`, `deploy-pages.yml`, `mutation.yml`, and `dependency-audit.yml` delegate to SHA-pinned `srmccray/platform-ci` reusable workflows.

## Linked User Stories

- [`US-0032`: Migrate CI guardrails, hooks, and ci.yml to SHA-pinned platform-ci](../../user_stories/accepted/us-0032-migrate-ci-guardrails-and-hooks-to-platform-ci.md)
- [`US-0033`: Migrate deploy, canary, pages, mutation, and dependency-audit workflows to platform-ci](../../user_stories/accepted/us-0033-migrate-deploy-canary-pages-mutation-and-audit-workflows-to-platform-ci.md)

## Implementing Backlog Tasks

- [`TASK-0076`: Migrate CI guardrails, git hooks, and ci.yml onto SHA-pinned platform-ci](../../backlog/complete/0076-migrate-ci-guardrails-and-hooks-onto-sha-pinned-platfo.md)
- [`TASK-0077`: Migrate deploy, canary, pages, mutation, and dependency-audit workflows to platform-ci](../../backlog/complete/0077-migrate-deploy-canary-pages-mutation-and-audit-workflo.md)

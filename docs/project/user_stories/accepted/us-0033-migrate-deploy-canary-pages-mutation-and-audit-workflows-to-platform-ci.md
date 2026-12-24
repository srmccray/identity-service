---
id: '0033'
title: "Migrate deploy, canary, pages, mutation, and dependency-audit workflows to platform-ci"
status: Accepted
created: 2026-12-23
persona: "Devon"
target_bc: "infra"
feature: "FEAT-CICD-33"
governing_prd: "PRD-0010"
scenarios:
  - "All three required branch-protection checks and thin reusable workflows run with OIDC and zero-build portal parity"
  - "Live auth.stephenmccray.com OIDC, JWKS, database, and portal smoke checks pass after cutover"
---

# US-0033 — Migrate deploy, canary, pages, mutation, and dependency-audit workflows to platform-ci

## Governing PRD
- [`PRD-0010: Shared Platform CI Cutover`](../../product/accepted/prd-0010-shared-platform-ci-cutover.md)

## User Story

**As a** Devon,
**I want** `deploy.yml`, `canary.yml`, `deploy-pages.yml`, `mutation.yml`, and `dependency-audit.yml` to delegate to SHA-pinned reusable workflows in `srmccray/platform-ci` while relocating `"Test & SpecOps Gate"` and `"PostgreSQL Alembic Migration Gate"` into `ci.yml`,
**So that** PR merges and serverless deployments stay gated, observable, and free of duplicated scripts.

## Acceptance Criteria

```gherkin
Scenario: All three required branch-protection checks and thin reusable workflows run with OIDC and zero-build portal parity
  Given ci.yml runs SpecOps Invariant & Health Check, Test & SpecOps Gate, and PostgreSQL Alembic Migration Gate
  When operational workflows call srmccray/platform-ci/.github/workflows/reusable-*.yml by 40-char commit SHA
  Then AWS preflight, zero-build portal S3 sync, ARM64 OIDC container smoke, alias rollback, 6-hour canary, Diataxis Pages, mutation gate, and cooldown audit are preserved

Scenario: Live auth.stephenmccray.com OIDC, JWKS, database, and portal smoke checks pass after cutover
  Given the migrated deploy and canary workflows run against main
  When invoking platform-ci smoke-check against https://auth.stephenmccray.com with --check-db and --check-oidc
  Then /healthz?check_db=true, /.well-known/jwks.json, /.well-known/openid-configuration, and / return HTTP 200
```

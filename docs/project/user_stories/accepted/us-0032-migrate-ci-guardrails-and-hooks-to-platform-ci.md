---
id: '0032'
title: "Migrate CI guardrails, hooks, and ci.yml to SHA-pinned platform-ci"
status: Accepted
created: 2026-12-23
persona: "Sam"
target_bc: "core"
feature: "FEAT-CI-32"
governing_prd: "PRD-0010"
scenarios:
  - "Dev-only SHA-pinned platform-ci enforces invariants without entering production exports"
  - "ci.yml uses SHA-pinned platform-ci actions and preserves SpecOps Invariant & Health Check"
---

# US-0032 — Migrate CI guardrails, hooks, and ci.yml to SHA-pinned platform-ci

## Governing PRD
- [`PRD-0010: Shared Platform CI Cutover`](../../product/accepted/prd-0010-shared-platform-ci-cutover.md)

## User Story

**As a** Sam,
**I want** `identity-service` to enforce file limits, DDD purity, 8-BC DAG, supply-chain pinning, branch protection, and SpecOps graph/PR guardrails via the dev-only SHA-pinned `platform-ci` CLI and composite actions,
**So that** shared CI/CD rules stay synchronized across polyrepo services without entering production Lambda or `identity-client` dependencies.

## Acceptance Criteria

```gherkin
Scenario: Dev-only SHA-pinned platform-ci enforces invariants without entering production exports
  Given platform-ci is pinned by 40-char commit SHA in dev dependencies and configured in pyproject.toml
  When running platform-ci invariants, supply-chain, and specops-guard CLI checks and exporting --no-dev --no-emit-workspace requirements
  Then all repository guardrails pass and platform-ci is absent from production exports

Scenario: ci.yml uses SHA-pinned platform-ci actions and preserves SpecOps Invariant & Health Check
  Given ci.yml references srmccray/platform-ci composite actions by 40-char commit SHA
  When inspecting ci.yml and installed git hooks
  Then SpecOps Invariant & Health Check, pip-audit, Playwright E2E, Portal/Infra CDK checks, and pre-commit/commit-msg/pre-push hooks are preserved
```

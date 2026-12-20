---
id: '0021'
title: "Locked Python and Node Dependencies with Zero Floating Installs"
status: Accepted
created: 2026-12-19
persona: "Sam"
target_bc: "infra"
feature: "FEAT-SEC-01"
governing_prd: "PRD-0007"
scenarios:
  - "Enforce exact Node/CDK versions, committed package-lock.json, ignore-scripts, npm ci, and npm audit"
  - "Lock Python dependencies and dev/CI tools in uv.lock with zero unpinned uvx executions"
  - "Audit both runtime and dev Python dependencies via pip-audit"
---

# US-0021 — Locked Python and Node Dependencies with Zero Floating Installs

## Governing PRD
- [`PRD-0007: Supply-Chain Pinning, Lockfile Hardening & Periodic Dependency Review`](../../product/accepted/prd-0007-supply-chain-pinning-and-periodic-dependency-review.md)

## User Story

**As** Sam (stewarding supply-chain security across Python and Node/CDK),
**I want** exact dependency pins, committed lockfiles for both `uv` and `infra` npm, `npm ci --ignore-scripts`, locked CI/dev tools instead of unpinned `uvx`, and full runtime+dev vulnerability auditing,
**So that** builds and git hooks never pull unreviewed `latest` packages or execute untrusted `postinstall` scripts.

## Acceptance Criteria

```gherkin
Scenario: Enforce exact Node/CDK versions, committed package-lock.json, ignore-scripts, npm ci, and npm audit
  Given "infra/package.json", "infra/package-lock.json", and "infra/.npmrc"
  When Node/CDK manifests and CI workflows are inspected
  Then "infra/package.json" specifies exact versions with zero caret or tilde ranges
  And "infra/.npmrc" sets "ignore-scripts=true", "save-exact=true", and "package-lock=true"
  And CI and deploy workflows run "npm ci --ignore-scripts" and "npm audit --audit-level=high"

Scenario: Lock Python dependencies and dev/CI tools in uv.lock with zero unpinned uvx executions
  Given "pyproject.toml", "uv.lock", ".github/workflows/", "scripts/hooks/", and "specops.toml"
  When Python manifests and tool invocations are inspected
  Then "ruff", "mypy", and "pip-audit" are declared in "[dependency-groups] dev" and locked in "uv.lock"
  And workflows, git hooks, and "specops.toml" invoke "uv run" with zero unpinned "uvx" calls

Scenario: Audit both runtime and dev Python dependencies via pip-audit
  Given ".github/workflows/ci.yml" and "uv.lock"
  When the Python supply-chain audit step executes
  Then "pip-audit" scans both runtime and dev dependency groups without skipping dev tools
```

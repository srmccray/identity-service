---
id: '0026'
title: "One-Command Local Sandbox with Stable Keys, Local Issuer and Worktree Isolation"
status: Accepted
created: 2026-12-20
persona: "Atlas"
target_bc: "devkit"
feature: "FEAT-DEVX-01"
governing_prd: "PRD-0009"
scenarios:
  - "Restarting the sandbox keeps previously minted tokens valid"
  - "Two worktrees run sandboxes concurrently without collisions"
  - "Doctor reports machine-readable health"
---

# US-0026 — One-Command Local Sandbox with Stable Keys, Local Issuer and Worktree Isolation

## Governing PRD
- [`PRD-0009: Local Developer Experience & Integration Sandbox`](../../product/accepted/prd-0009-local-developer-experience-and-integration-sandbox.md)

## User Story

As **Theo** (iterating on identity-service dozens of times per hour) and **Atlas** (an agent in a parallel git worktree),
**I want** one non-interactive command that starts a migrated, hot-reloading sandbox with a persistent signing key, a local issuer, and its own port and isolated local PostgreSQL 16 database (with zero cloud dependency),
**So that** my tokens and sessions survive reloads and parallel worktrees never collide.

## Acceptance Criteria

```gherkin
Scenario: Restarting the sandbox keeps previously minted tokens valid
  Given a sandbox started with "dev.py up" and a token issued through the public OIDC token endpoint
  When the sandbox process is reloaded
  Then the same token is verified against "/.well-known/jwks.json"
  And verification succeeds and the "iss" claim equals the local issuer URL

Scenario: Two worktrees run sandboxes concurrently without collisions
  Given two git worktrees each running "dev.py up"
  When both sandboxes finish startup
  Then each serves "/healthz?check_db=true" with 200 on a different port using an isolated per-worktree database

Scenario: Doctor reports machine-readable health
  Given a running sandbox
  When "dev.py doctor --json" executes
  Then the JSON lists issuer, port, database, key id, and a passing health status with exit code 0
```

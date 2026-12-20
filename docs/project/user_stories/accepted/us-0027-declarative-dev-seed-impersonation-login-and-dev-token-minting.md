---
id: '0027'
title: "Declarative Dev Seed, Impersonation Login and Dev Token Minting"
status: Accepted
created: 2026-12-20
persona: "Nina"
target_bc: "devkit"
feature: "FEAT-DEVX-02"
governing_prd: "PRD-0009"
scenarios:
  - "Seeding is idempotent and reuses the production client manifest format"
  - "Minting a workspace-scoped token for a seeded user"
  - "Impersonation login completes the OIDC flow without a password"
---

# US-0027 — Declarative Dev Seed, Impersonation Login and Dev Token Minting

## Governing PRD
- [`PRD-0009: Local Developer Experience & Integration Sandbox`](../../product/accepted/prd-0009-local-developer-experience-and-integration-sandbox.md)

## User Story

As **Nina** (building a new system against identity before production onboarding),
**I want** seeded users, workspaces, OIDC clients, and a command that mints or impersonates tokens for them,
**So that** I can exercise my app's login and RBAC paths in seconds without hand-registering data.

## Acceptance Criteria

```gherkin
Scenario: Seeding is idempotent and reuses the production client manifest format
  Given "config/dev-seed.json" referencing a client manifest
  When "dev.py seed" runs twice
  Then the resulting users, workspace, clients, and M2M account are identical after both runs

Scenario: Minting a workspace-scoped token for a seeded user
  Given a seeded user and workspace
  When "dev.py token --user owner --workspace household --client movie-ranking-web" executes
  Then the printed JWT verifies against local JWKS with the workspace role and permission claims

Scenario: Impersonation login completes the OIDC flow without a password
  Given a seeded user and a registered local client
  When the browser calls "/_dev/login-as" then starts the Authorization Code + PKCE flow
  Then the client receives a code that exchanges for tokens
```

---
id: '0008'
title: "Workspace and Application RBAC Roles and Deterministic Permission Evaluation"
status: Accepted
created: 2026-12-17
persona: "Marcus"
target_bc: "authz"
feature: "FEAT-AUTHZ-01"
governing_prd: "PRD-0002"
scenarios:
  - "Define built-in and custom resource-action roles scoped to a workspace or client app"
  - "Embed workspace role claims in scoped tokens and evaluate permissions deterministically"
---

# US-0008 — Workspace and Application RBAC Roles and Deterministic Permission Evaluation

## Governing PRD
- [`PRD-0002: Collaborative Workspaces, Scoped RBAC, WebAuthn Passkeys/MFA & M2M Credentials`](../../product/accepted/prd-0002-workspaces-rbac-passkeys-mfa-and-m2m.md)

## User Story

**As** Marcus,
**I want** to assign `owner`, `editor`, `viewer`, or custom `resource:action` roles to workspace members and service accounts,
**So that** downstream apps like `movie-ranking` v2 enforce who can view versus modify shared lists and administrative features.

## Acceptance Criteria

```gherkin
Scenario: Define built-in and custom resource-action roles scoped to a workspace or client app
  Given Marcus is an "owner" of workspace "friday-movie-club"
  When Marcus creates a custom role "curator" with permissions ["watchlist:read", "watchlist:write"] via POST "/v1/workspaces/{workspace_id}/roles"
  And assigns "curator" to Elena
  Then GET "/v1/workspaces/{workspace_id}/members" reflects Elena's "curator" role binding
```

```gherkin
Scenario: Embed workspace role claims in scoped tokens and evaluate permissions deterministically
  Given Elena holds role "curator" with ["watchlist:read", "watchlist:write"] in "friday-movie-club"
  When a service calls POST "/v1/authz/evaluate" for Elena on "watchlist:write" and "watchlist:delete"
  Then "watchlist:write" returns {"allowed": true} and "watchlist:delete" returns {"allowed": false}
```

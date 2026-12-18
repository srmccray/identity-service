---
id: '0007'
title: "Optional Shared Workspaces, Group Invitations, and Membership Isolation"
status: Accepted
created: 2026-12-17
persona: "Marcus"
target_bc: "tenants"
feature: "FEAT-TENANTS-01"
governing_prd: "PRD-0002"
scenarios:
  - "Create an optional shared workspace without disrupting personal workspace-free usage"
  - "Invite a member via single-use invitation token and accept membership"
  - "Enforce strict workspace isolation against non-member cross-workspace requests"
---

# US-0007 — Optional Shared Workspaces, Group Invitations, and Membership Isolation

## Governing PRD
- [`PRD-0002: Collaborative Workspaces, Scoped RBAC, WebAuthn Passkeys/MFA & M2M Credentials`](../../product/accepted/prd-0002-workspaces-rbac-passkeys-mfa-and-m2m.md)

## User Story

**As** Marcus (organizing a Household Watchlist or Friday Movie Club),
**I want** to create an optional shared workspace and invite members without forcing personal users into an organization,
**So that** families, friend groups, and teams can collaborate safely inside `movie-ranking` v2 and future apps.

## Acceptance Criteria

```gherkin
Scenario: Create an optional shared workspace without disrupting personal workspace-free usage
  Given Marcus holds a global user account
  When Marcus sends POST "/v1/workspaces" with name "Friday Movie Club" and slug "friday-movie-club"
  Then the response status is 201 and Marcus is assigned the "owner" membership
  And Marcus can still authenticate in his personal context without a workspace filter
```

```gherkin
Scenario: Invite a member via single-use invitation token and accept membership
  Given Marcus creates an invitation via POST "/v1/workspaces/{workspace_id}/invitations" for "elena@example.com" with role "editor"
  When Elena accepts the invitation via POST "/v1/workspaces/invitations/accept" with the token
  Then the response status is 200 and Elena appears in GET "/v1/workspaces/{workspace_id}/members" with role "editor"
  And replaying the consumed invitation token returns 400 Bad Request
```

```gherkin
Scenario: Enforce strict workspace isolation against non-member cross-workspace requests
  Given a user who is not a member of workspace "friday-movie-club"
  When that user requests GET "/v1/workspaces/{workspace_id}/members"
  Then the response status is 403 Forbidden with zero workspace member data exposed
```

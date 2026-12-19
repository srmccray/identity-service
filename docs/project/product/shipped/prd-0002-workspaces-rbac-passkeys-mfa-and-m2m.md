---
id: '0002'
title: Collaborative Workspaces, Scoped RBAC, WebAuthn Passkeys/MFA & M2M Credentials
status: Shipped
shipped_date: 2026-12-19
created: 2026-12-17
target_persona: Marcus, Elena, Priya, Devon
component: tenants
---

# PRD-0002 — Collaborative Workspaces, Scoped RBAC, WebAuthn Passkeys/MFA & M2M Credentials

## Who this is for

- **Marcus (Workspace & Group Organizer)**: Creates optional shared workspaces/groups (such as a Household Watchlist, Friday Movie Club, or B2B Tenant), invites members, and manages `owner` / `editor` / `viewer` or custom RBAC roles.
- **Elena (Consumer & Multi-App User)**: Enrolls WebAuthn Passkeys or TOTP MFA once in the Hosted Portal (`auth.stephenmccray.com/account`) and switches cleanly between her personal context and shared group workspaces.
- **Priya (Downstream App Architect)**: Checks workspace roles and `resource:action` permissions in `movie-ranking` v2 and provisions scoped M2M service accounts/API keys for background jobs without touching any login UI.
- **Devon (Serverless Platform & Security Operator)**: Audits workspace membership, RBAC policy, M2M credential, and enterprise federation changes in the hash-chained audit trail.

## What the person cannot do today

- Personal consumer accounts cannot form shared multi-user spaces (e.g., collaborative household movie lists or clubs) with isolated membership boundaries and role-based write controls.
- Users cannot enroll phishing-resistant WebAuthn Passkeys or TOTP second factors across `*.stephenmccray.com` applications.
- Automated scripts, CLI importers, and service-to-service jobs lack scoped machine credentials (`client_credentials` or rotatable API keys) decoupled from human sessions.

## What good looks like

1. **Optional Shared Workspaces, Invitations & Portal Switcher (`tenants`, `portal`)**:
   - Users remain frictionless global principals by default and can optionally create workspaces (`POST /v1/workspaces`), invite/accept/remove members, request workspace-scoped tokens, and switch between Personal and workspace contexts in the Hosted Portal without duplicating accounts.
2. **Workspace & Application RBAC Policy Engine (`authz`)**:
   - Built-in (`owner`, `admin`, `editor`, `viewer`) and custom `resource:action` roles scoped per workspace or client application, embedded as compact JWT claims and queryable via `POST /v1/authz/evaluate`.
3. **WebAuthn Passkeys & TOTP MFA in Hosted Portal (`authn`, `portal`)**:
   - FIDO2/WebAuthn Passkey registration & passwordless/step-up assertion plus RFC 6238 TOTP enrollment + recovery codes inside `auth.stephenmccray.com`, propagating `amr` (`pwd`, `otp`, `hwk`/`passkey`) claims to downstream apps with zero downstream frontend changes.
4. **Scoped M2M Service Accounts, API Keys & Enterprise OIDC Federation (`authn`)**:
   - Service accounts supporting OAuth2 `client_credentials` and prefix-tagged rotatable API keys, plus per-workspace upstream OIDC SSO federation.

## What this does not do

- Does not break personal workspace-free sign-in for consumer users who never join a shared group.
- Does not implement seat-based SaaS billing or payment invoicing.

## Checkable Outcomes

1. Creating a workspace via `POST /v1/workspaces` assigns the creator the `owner` role (`201 Created`) without altering their global personal identity, and cross-workspace requests by non-members return HTTP `403 Forbidden` with zero member or metadata leakage.
2. Inviting a member via `POST /v1/workspaces/{workspace_id}/invitations` and accepting the single-use invitation token grants the specified workspace role (`200 OK`) and emits a `workspace.member_added` audit event; replaying or using an expired invitation token returns HTTP `400 Bad Request`.
3. Evaluating permissions via `POST /v1/authz/evaluate` (or inspecting workspace-scoped JWT claims via `identity-client`) deterministically grants or denies `resource:action` permissions matching the principal's assigned workspace and application roles.
4. Enrolling TOTP MFA (`POST /v1/auth/mfa/totp/enroll`) or a WebAuthn Passkey (`POST /v1/auth/passkeys/register/*`) requires step-up verification in the Hosted Portal before issuing full-assurance tokens containing `amr` claims and rejects invalid assertions with HTTP `401 Unauthorized`.
5. Creating a scoped M2M API key via `POST /v1/service-accounts/{id}/api-keys` returns the plaintext secret once on HTTP `201 Created`, issues scoped tokens only for permitted `aud`/scopes, and rejects revoked keys immediately with HTTP `401 Unauthorized`.
6. Configuring an upstream OIDC identity provider on a workspace via `POST /v1/workspaces/{workspace_id}/federation/oidc` completes Authorization Code exchange with verified `id_token` claims and maps authenticated users into the target workspace membership.

## Linked User Stories

- [US-0007: Optional Shared Workspaces, Group Invitations, and Membership Isolation](../../user_stories/accepted/us-0007-optional-shared-workspaces-and-invitations.md)
- [US-0008: Workspace and Application RBAC Roles and Deterministic Permission Evaluation](../../user_stories/accepted/us-0008-workspace-and-app-rbac-permission-evaluation.md)
- [US-0009: WebAuthn Passkeys, TOTP MFA Step-Up, Scoped M2M API Keys, and Upstream OIDC Federation](../../user_stories/accepted/us-0009-passkeys-totp-mfa-m2m-keys-and-oidc-federation.md)

## Implementing Backlog Tasks

- `TASK-0011`: Optional Shared Workspaces, Memberships, and Isolation (`tenants`)
- `TASK-0027`: Workspace Single-Use Invitations, Audit Events, and Removal Webhooks (`tenants`)
- `TASK-0012`: Workspace and Application RBAC Roles and Deterministic Policy Evaluation (`authz`)
- `TASK-0028`: Workspace-Scoped JWT Claims and SDK Offline RBAC Verifier (`sdk`)
- `TASK-0029`: Hosted Portal Workspace Switcher and Invitations UI (`portal`)
- `TASK-0013`: RFC 6238 TOTP MFA Backend, Recovery Codes, and `amr` Propagation (`authn`)
- `TASK-0030`: WebAuthn Passkeys Backend and `amr` Propagation (`authn`)
- `TASK-0031`: Hosted Portal TOTP and Passkey Enrollment and Step-Up UI (`portal`)
- `TASK-0014`: Scoped M2M Service Accounts and Rotatable API Keys (`authn`)
- `TASK-0032`: Workspace Upstream Enterprise OIDC Federation (`authn`)
- `TASK-0033`: Milestone 2 Diataxis Docs and End-to-End `PRD-0002` BDD Verification (`core`)

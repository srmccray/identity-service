---
title: "Optional Shared Workspaces & Invitations Guide"
bounded_context: "tenants"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0002"
governing_story: "US-0007"
---

# Optional Shared Workspaces & Invitations (`tenants`)

Users remain frictionless global principals with zero forced organizations. Create a shared workspace only when groups collaborate (e.g., Household Watchlist, Friday Movie Club, or B2B Org).

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/workspaces` | Create a workspace (`201`); caller becomes `owner`. |
| `GET` | `/v1/workspaces` | List workspaces the caller belongs to. |
| `GET` | `/v1/workspaces/{id}/members` | List members (`403` for non-members). |
| `PATCH` | `/v1/workspaces/{id}/members/{user_id}` | Update member role (`owner`/`admin`; last-owner guard). |
| `DELETE` | `/v1/workspaces/{id}/members/{user_id}` | Remove member; emits `workspace.member_removed` audit + webhook. |
| `POST` | `/v1/workspaces/{id}/invitations` | Create single-use invite (`token` returned once). |
| `GET` | `/v1/workspaces/{id}/invitations` | List invitations (raw tokens never returned). |
| `DELETE` | `/v1/workspaces/{id}/invitations/{invite_id}` | Revoke pending invitation. |
| `POST` | `/v1/workspaces/invitations/accept` | Accept valid unexpired invite once (`400` on replay/mismatch). |

## Specifications & Traceability
- **Governing PRD**: [PRD-0002](../../project/product/accepted/prd-0002-workspaces-rbac-passkeys-mfa-and-m2m.md)
- **User Story**: [US-0007](../../project/user_stories/accepted/us-0007-optional-shared-workspaces-and-invitations.md)

---
title: "Workspaces, Memberships & Invitations Technical Reference"
bounded_context: "tenants"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0002"
governing_story: "US-0007"
---

# Workspaces, Memberships & Invitations Reference (`tenants`)

Optional collaborative workspaces (e.g., Household Watchlist, Movie Club, B2B Org) without forcing organization creation on personal accounts.

## Endpoints

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /v1/workspaces` | Bearer / Cookie | List workspaces the authenticated user belongs to |
| `POST /v1/workspaces` | Bearer / Cookie | Create a workspace (creator becomes `owner`) |
| `GET /v1/workspaces/{workspace_id}/members` | Member | List active members and roles |
| `PATCH /v1/workspaces/{workspace_id}/members/{member_user_id}` | `owner` / `admin` | Update a member's role |
| `DELETE /v1/workspaces/{workspace_id}/members/{member_user_id}` | `owner` / `admin` | Remove a member from the workspace |
| `GET /v1/workspaces/{workspace_id}/invitations` | `owner` / `admin` | List pending invitations |
| `POST /v1/workspaces/{workspace_id}/invitations` | `owner` / `admin` | Create a single-use SHA-256-hashed invitation token (returns raw token once) |
| `DELETE /v1/workspaces/{workspace_id}/invitations/{invitation_id}` | `owner` / `admin` | Revoke a pending invitation |
| `POST /v1/workspaces/invitations/accept` | Bearer / Cookie | Consume invitation token and add member (`409`/`400` on replay or expiry) |

## Specifications & Traceability
- **Governing PRD**: [PRD-0002](../../project/product/shipped/prd-0002-workspaces-rbac-passkeys-mfa-and-m2m.md)
- **User Story**: [US-0007](../../project/user_stories/accepted/us-0007-optional-shared-workspaces-and-invitations.md)
- **Visualizer**: [Explore `tenants` in 2D Visualizer](../../visualizer/?focus=tenants#tab=canvas&focus=tenants)

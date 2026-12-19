---
title: "Workspace & Application RBAC Technical Reference"
bounded_context: "authz"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0002"
governing_story: "US-0008"
---

# Workspace & Application RBAC Reference (`authz`)

Deterministic default-deny RBAC policy engine supporting built-in roles (`owner`, `admin`, `editor`, `viewer`), custom `resource:action` roles, and wildcard matching (`resource:*`, `*:*`).

## Endpoints

- `POST /v1/workspaces/{workspace_id}/roles` (`owner`/`admin`): define a custom role with validated `resource:action` permissions.
- `GET /v1/workspaces/{workspace_id}/roles`: list built-in and custom roles for the workspace.
- `POST /v1/workspaces/{workspace_id}/members/{user_id}/roles` (`owner`/`admin`): assign a role binding onto a workspace member.
- `POST /v1/authz/evaluate`: evaluate `{"subject_id", "permission", "workspace_id", "client_id"}` → `{"allowed": bool, "roles": [...], "permissions": [...]}`.
- `POST /v1/auth/workspace-token`: mint an `EdDSA` access token containing `ws_id`, `workspace_id`, `ws_role`, and sorted `perms` (`403` for non-members).

## Downstream Offline Verification (`identity-client`)

```python
from identity_client import require_permission

@app.post("/watchlists")
async def create_item(principal=Depends(require_permission("watchlist:write", principal_dep=current_principal))):
    return {"ws_id": principal.ws_id, "ws_role": principal.ws_role}
```

## Specifications & Traceability
- **Governing PRD**: [PRD-0002](../../project/product/accepted/prd-0002-workspaces-rbac-passkeys-mfa-and-m2m.md)
- **User Story**: [US-0008](../../project/user_stories/accepted/us-0008-workspace-and-app-rbac-permission-evaluation.md)

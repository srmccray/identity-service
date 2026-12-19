Feature: Workspace and application RBAC roles and permission evaluation (US-0008)

  Scenario: Define built-in and custom resource-action roles scoped to a workspace or client app
    Given Marcus is an "owner" of workspace "friday-movie-club"
    When Marcus creates a custom role "curator" with permissions ["watchlist:read", "watchlist:write"] via POST "/v1/workspaces/{workspace_id}/roles"
    And assigns "curator" to Elena
    Then GET "/v1/workspaces/{workspace_id}/members" reflects Elena's "curator" role binding

  Scenario: Embed workspace role claims in scoped tokens and evaluate permissions deterministically
    Given Elena holds role "curator" with ["watchlist:read", "watchlist:write"] in "friday-movie-club"
    When a service calls POST "/v1/authz/evaluate" for Elena on "watchlist:write" and "watchlist:delete"
    Then "watchlist:write" returns {"allowed": true} and "watchlist:delete" returns {"allowed": false}

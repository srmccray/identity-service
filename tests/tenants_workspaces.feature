Feature: Optional shared workspaces, invitations, and membership isolation (US-0007)

  Scenario: Create an optional shared workspace without disrupting personal workspace-free usage
    Given Marcus holds a global user account
    When Marcus sends POST "/v1/workspaces" with name "Friday Movie Club" and slug "friday-movie-club"
    Then the response status is 201 and Marcus is assigned the "owner" membership
    And Marcus can still authenticate in his personal context without a workspace filter

  Scenario: Invite a member via single-use invitation token and accept membership
    Given Marcus creates an invitation via POST "/v1/workspaces/{workspace_id}/invitations" for "elena@example.com" with role "editor"
    When Elena accepts the invitation via POST "/v1/workspaces/invitations/accept" with the token
    Then the response status is 200 and Elena appears in GET "/v1/workspaces/{workspace_id}/members" with role "editor"
    And replaying the consumed invitation token returns 400 Bad Request

  Scenario: Enforce strict workspace isolation against non-member cross-workspace requests
    Given a user who is not a member of workspace "friday-movie-club"
    When that user requests GET "/v1/workspaces/{workspace_id}/members"
    Then the response status is 403 Forbidden with zero workspace member data exposed

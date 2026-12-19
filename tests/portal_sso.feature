Feature: Hosted Auth and Account Portal (auth.stephenmccray.com) with Multi-App Silent SSO

  Scenario: Render per-client branding during OIDC PKCE login flow on auth.stephenmccray.com
    Given "movie-ranking-web" is registered with display_name "Movie Ranking" and redirect_uri "https://movies.stephenmccray.com/auth/callback"
    When an unauthenticated user visits "/oauth/authorize" for "movie-ranking-web" with an S256 PKCE challenge
    Then the Hosted Portal renders "Sign in to Movie Ranking"
    And submitting valid credentials redirects to "https://movies.stephenmccray.com/auth/callback" with a single-use "code" and matching "state"

  Scenario: Complete silent SSO (prompt=none) into a second registered application without re-prompting
    Given Elena already holds an active httpOnly portal session cookie at "auth.stephenmccray.com"
    When a second registered client "watchlist-app" requests GET "/oauth/authorize" with "prompt=none" and S256 PKCE
    Then "/oauth/authorize" immediately redirects back to "watchlist-app" with a valid authorization "code" without prompting for credentials

  Scenario: Manage linked providers, active sessions, and account deletion with double-submit CSRF enforcement
    Given Elena is signed into the Hosted Account Portal "/account"
    When a browser script sends POST "/v1/users/me/sessions/revoke-others" without a matching "X-CSRF-Token" header
    Then the response status is 403 Forbidden
    When the portal sends the request with the matching "X-CSRF-Token" header
    Then the response status is 200 and all other active refresh sessions are revoked
    And deleting the account with matching "X-CSRF-Token" returns 204 and invalidates the portal session

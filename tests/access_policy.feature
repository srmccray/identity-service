Feature: Access policy controls for password auth and email allowlist

  Scenario: Disable password auth endpoints when ALLOW_PASSWORD_AUTH is false
    Given an identity service configured with ALLOW_PASSWORD_AUTH=false and ALLOWED_EMAILS
    When a client checks GET "/v1/auth/config" and attempts password registration and login
    Then auth config reports password_auth_enabled false and google_auth_enabled true
    And password registration and login endpoints return HTTP 403

  Scenario: Enforce ALLOWED_EMAILS case-insensitively during Google OAuth sign-in
    Given an identity service configured with ALLOW_PASSWORD_AUTH=false and ALLOWED_EMAILS
    When an unlisted email completes Google OAuth versus an allowlisted email
    Then the unlisted email is redirected with error "access_denied" without a session cookie
    And the allowlisted email signs in and receives a "portal_session" cookie

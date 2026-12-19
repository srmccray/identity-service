Feature: Google Social Sign-In and Browser-Bound Account Linking

  Scenario: Sign in or auto-provision account via verified Google OIDC callback without URL tokens
    Given a valid Postgres-persisted Google OAuth login state
    When Google redirects to the callback with a valid code and verified email
    Then the response sets portal_session and csrf_token cookies and emits zero tokens in the redirect URL

  Scenario: Bind explicit Google account linking to the initiating browser session
    Given authenticated user Elena starts Google account linking
    When a different browser session submits the callback with Elena's link state
    Then the callback redirects with session_mismatch and performs zero identity mutations

  Scenario: Prevent unlinking Google when it is the user's sole active login factor
    Given a Google-only user with has_password false
    When the user calls DELETE on the Google identity with X-CSRF-Token
    Then the server rejects the unlink with 409 Conflict until a password is set

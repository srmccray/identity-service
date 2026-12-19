Feature: OIDC PKCE Authorization, Rotating Refresh Sessions, and Multi-App Silent SSO

  Scenario: Exchange OIDC authorization code with S256 PKCE verifier and reject mismatched verifiers
    Given a registered OIDC client "movie-ranking-web" and an authenticated user
    When an authorization code is issued for an S256 PKCE challenge
    Then exchanging the code with a mismatched code_verifier returns 400
    And exchanging a fresh code with the matching code_verifier returns 200 with EdDSA tokens

  Scenario: Rotate single-use refresh tokens and revoke entire session family on token replay
    Given an active OIDC refresh token RT-1
    When the client rotates RT-1 to RT-2 and an attacker replays RT-1
    Then replaying RT-1 returns 401 and subsequent use of RT-2 also returns 401

  Scenario: Complete silent SSO and enforce double-submit CSRF on cookie sessions
    Given a user with an active httpOnly portal_session cookie and a second registered app "watchlist-app"
    When "watchlist-app" calls authorize with prompt=none
    Then authorize redirects with an authorization code without prompting
    And unsafe session revocation without X-CSRF-Token returns 403 while matching X-CSRF-Token returns 200

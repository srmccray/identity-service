Feature: Milestone 5 local developer experience and integration sandbox (US-0026..US-0030)

  Scenario: Production safety guard hides dev routes and blocks local mode on Lambda
    Given the production app and offline OpenAPI exporter
    When /_dev/status and /_dev/login-as are requested
    Then both return 404 and OpenAPI lists zero dev routes
    And local mode refuses startup when AWS_LAMBDA_FUNCTION_NAME is set

  Scenario: Worktree sandbox keeps persistent keys across reloads and isolates ports and databases
    Given two isolated worktree directories prepared with devkit
    When a token is minted before reload and verified after reload
    Then the token verifies against /.well-known/jwks.json and each worktree gets a distinct port and database

  Scenario: Declarative seed, impersonation, and dev token minting work end-to-end
    Given config/dev-seed.json applied twice through public frontdoors
    When a seeded user impersonates via /_dev/login-as and mints a workspace token
    Then seeding is idempotent and the minted token verifies via identity-client

  Scenario: File-backed mailbox, webhook auto-dispatch, and mock upstream IdP work offline
    Given a local app with dev_mailbox_dir, webhook auto-dispatch, and /_dev/upstream-idp
    When password reset, password change, and mock Google login execute
    Then the reset link works, signed user.updated arrives automatically, and Google login issues a session

  Scenario: Offline identity_client.testing kit verifies tokens and webhooks with zero network
    Given an offline LocalIssuer and sign_test_webhook helper
    When tokens and webhooks are verified
    Then valid tokens and signatures succeed while expired or tampered inputs are rejected

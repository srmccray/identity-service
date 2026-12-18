Feature: Zero-DB Offline JWKS Token and Webhook Verification via identity-client FastAPI SDK

  Scenario: Verify EdDSA access tokens offline in a downstream FastAPI route with zero database queries
    Given a downstream FastAPI app configured with "identity_client" targeting audience "movie-ranking-api"
    And JWKS public keys are cached in the verifier
    When a client calls a protected route with a valid EdDSA Bearer token for "movie-ranking-api"
    Then the route receives a typed Principal containing "sub", "email", "roles", and "amr" with zero outbound HTTP or DB calls
    And tokens with an expired "exp" or wrong "aud" return 401 Unauthorized

  Scenario: Refresh cached JWKS automatically on unknown kid during signing key rotation
    Given identity-service rotates to a new Ed25519 key "kid-2" while retaining "kid-1" in "/.well-known/jwks.json"
    When a downstream route receives a token signed with unknown "kid-2"
    Then "identity_client" refreshes the JWKS endpoint once with rate-limited single-flight protection and validates the token cleanly

  Scenario: Verify HMAC-SHA256 signed lifecycle webhooks and reject tampered or stale deliveries
    Given a webhook payload for event "user.deleted" signed with timestamp and HMAC-SHA256 header "X-Identity-Signature"
    When the downstream webhook endpoint validates the request via "verify_webhook_signature"
    Then authentic payloads within the replay window return a typed LifecycleWebhookEvent
    And tampered bodies or timestamps outside the tolerance window raise WebhookVerificationError

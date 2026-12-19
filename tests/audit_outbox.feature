Feature: Hash-Chained Security Audit Trail and Transactional Webhook Outbox
  As an operator of identity-service
  I want tamper-evident hash-chained audit logs and signed transactional webhooks
  So that security events are verifiable and downstream apps react reliably to user deletions

  Scenario: Append tamper-evident hash-chained audit entries on every authentication and credential mutation
    Given an initialized identity-service application with admin access
    When multiple security audit events are recorded through the audit service
    And the operator queries GET "/v1/audit-events" and GET "/v1/audit-events/verify"
    Then all events link sequentially via SHA-256 hashes and verification succeeds

  Scenario: Detect tampered security audit records via chain verification
    Given an initialized identity-service application with admin access
    And a sequence of valid audit events is stored
    When an audit record payload is altered directly in storage
    And the operator queries GET "/v1/audit-events/verify"
    Then chain verification reports an invalid chain at the tampered sequence

  Scenario: Deliver signed user.deleted webhooks reliably from a Postgres transactional outbox
    Given an initialized identity-service application with admin access
    And a webhook subscriber registered for "user.deleted" events
    When a "user.deleted" lifecycle event is enqueued inside a database transaction
    And the operator triggers POST "/v1/admin/webhooks/dispatch"
    Then the subscriber receives a valid HMAC-SHA256 signed "user.deleted" webhook
    And listing webhooks via GET "/v1/admin/webhooks" redacts the signing secret

  Scenario: Synthesize AWS CDK serverless stack with edge-cached JWKS and offline OpenAPI export
    Given the repository configuration and FastAPI application
    When offline OpenAPI export and CDK stack checks run in CI
    Then deterministic "openapi.json" is emitted without a live database
    And the CDK stack defines S3 OAC for "portal/", CloudFront caching on "/.well-known/*", and ARM64 Python 3.13 Lambda with SSM parameters

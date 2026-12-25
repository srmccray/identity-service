Feature: Declarative OIDC client manifests for downstream apps (US-0016, TASK-0086)

  Scenario: local-weather-web is seeded idempotently with Google-only sign-in
    Given the config/clients.local-weather.json manifest
    When seed_clients applies it twice against a fresh identity service
    Then the first run creates local-weather-web and the second reports it unchanged
    And GET /v1/oidc/clients/local-weather-web lists the production callback and allowed_auth_methods ["google"]

  Scenario: Every client manifest is valid and safe
    Given every config/clients.*.json manifest
    When each is loaded through seed_clients.load_client_manifest
    Then client_ids are unique across manifests and every non-loopback redirect URI uses https

Feature: Scoped M2M API keys and workspace upstream OIDC federation (US-0009)

  Scenario: Issue and immediately revoke scoped M2M service account API keys
    Given Priya creates a service account for "movie-ranking-importer" with scope "movies:import"
    When Priya calls POST "/v1/service-accounts/{id}/api-keys"
    Then the response status is 201 returning the secret API key once
    And revoking the key via DELETE "/v1/service-accounts/{id}/api-keys/{key_id}" causes subsequent token exchanges with that key to return 401 Unauthorized

  Scenario: Federate workspace login via an upstream enterprise OIDC identity provider
    Given a workspace configures an upstream OIDC provider at POST "/v1/workspaces/{workspace_id}/federation/oidc"
    When a user completes the upstream OIDC Authorization Code callback with a verified ID token
    Then the user is authenticated and mapped into the workspace membership cleanly

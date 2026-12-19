Feature: Global User Registration and Legacy Bcrypt Migration
  As Elena, a consumer and multi-app user
  I want to register a global personal account and retain my migrated movie-ranking v1 credentials and UUID
  So that my account works seamlessly without forced organizations or password resets

  Scenario: Register a global personal account without forced organization creation
    Given no user exists with email "elena@example.com"
    When a client sends POST "/v1/users" with email "elena@example.com" and a valid password
    Then the response status is 201
    And the response JSON includes a canonical UUID "id", "email", "has_password": true, and "linked_identities": []
    And no plaintext password or hash field appears in the response payload

  Scenario: Migrate a movie-ranking v1 bcrypt user preserving UUID and upgrade hash to Argon2id on login
    Given an admin imports a movie-ranking v1 user via POST "/v1/admin/migrations/users" with UUID "11111111-2222-3333-4444-555555555555" and a legacy "$2b$12$" bcrypt password hash
    When the user authenticates with their original v1 password
    Then authentication succeeds with matching UUID "11111111-2222-3333-4444-555555555555"
    And the stored hash upgrades to Argon2id and subsequent logins verify against Argon2id

  Scenario: Set a password on a Google-born passwordless account and reset via single-use token
    Given an authenticated Google-born user whose GET "/v1/users/me" reports "has_password": false
    When the user sends POST "/v1/users/me/password" with a valid new password
    Then GET "/v1/users/me" reports "has_password": true and POST "/v1/auth/login" succeeds with that password
    And requesting POST "/v1/auth/password-reset/request" issues a single-use token that updates the password once and returns 400 on replay

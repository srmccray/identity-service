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

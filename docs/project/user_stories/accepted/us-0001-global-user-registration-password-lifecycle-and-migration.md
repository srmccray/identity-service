---
id: '0001'
title: "Global User Registration, Password Lifecycle, and Legacy Bcrypt Migration"
status: Accepted
created: 2026-12-17
persona: "Elena"
target_bc: "identity"
feature: "FEAT-IDENTITY-01"
governing_prd: "PRD-0001"
scenarios:
  - "Register a global personal account without forced organization creation"
  - "Migrate a movie-ranking v1 bcrypt user preserving UUID and upgrade hash to Argon2id on login"
  - "Set a password on a Google-born passwordless account and reset via single-use token"
---

# US-0001 — Global User Registration, Password Lifecycle, and Legacy Bcrypt Migration

## Governing PRD
- [`PRD-0001: Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration`](../../product/accepted/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md)

## User Story

**As** Elena (a consumer & multi-app user),
**I want** to register a personal account, keep my migrated `movie-ranking` v1 credentials and `UUID`, and set, change, or reset my password regardless of whether I originally signed up with Google,
**So that** my account works seamlessly across `movies.stephenmccray.com` and future applications without forced password resets or locked-out login methods.

## Acceptance Criteria

```gherkin
Scenario: Register a global personal account without forced organization creation
  Given no user exists with email "elena@example.com"
  When a client sends POST "/v1/users" with email "elena@example.com" and a valid password
  Then the response status is 201
  And the response JSON includes a canonical UUID "id", "email", "has_password": true, and "linked_identities": []
  And no plaintext password or hash field appears in the response payload
```

```gherkin
Scenario: Migrate a movie-ranking v1 bcrypt user preserving UUID and upgrade hash to Argon2id on login
  Given an admin imports a movie-ranking v1 user via POST "/v1/admin/migrations/users" with UUID "11111111-2222-3333-4444-555555555555" and a legacy "$2b$12$" bcrypt password hash
  When the user authenticates via POST "/v1/auth/login" with their original v1 password
  Then the response status is 200
  And the issued JWT "sub" claim equals "11111111-2222-3333-4444-555555555555"
  And subsequent logins verify against an upgraded Argon2id hash
```

```gherkin
Scenario: Set a password on a Google-born passwordless account and reset via single-use token
  Given an authenticated Google-born user whose GET "/v1/users/me" reports "has_password": false
  When the user sends POST "/v1/users/me/password" with a valid new password
  Then GET "/v1/users/me" reports "has_password": true and POST "/v1/auth/login" succeeds with that password
  And requesting POST "/v1/auth/password-reset/request" issues a single-use token that updates the password once and returns 400 on replay
```

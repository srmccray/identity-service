---
id: '0009'
title: "WebAuthn Passkeys, TOTP MFA Step-Up, Scoped M2M API Keys, and Upstream OIDC Federation"
status: Accepted
created: 2026-12-17
persona: "Elena"
target_bc: "authn"
feature: "FEAT-AUTHN-03"
governing_prd: "PRD-0002"
scenarios:
  - "Enroll and authenticate with a WebAuthn Passkey or TOTP MFA factor inside the Hosted Portal"
  - "Issue and immediately revoke scoped M2M service account API keys"
  - "Federate workspace login via an upstream enterprise OIDC identity provider"
---

# US-0009 — WebAuthn Passkeys, TOTP MFA Step-Up, Scoped M2M API Keys, and Upstream OIDC Federation

## Governing PRD
- [`PRD-0002: Collaborative Workspaces, Scoped RBAC, WebAuthn Passkeys/MFA & M2M Credentials`](../../product/accepted/prd-0002-workspaces-rbac-passkeys-mfa-and-m2m.md)

## User Story

**As** Elena and Priya,
**I want** Passkey and TOTP MFA authentication handled centrally inside `auth.stephenmccray.com` alongside scoped M2M API keys and workspace OIDC federation,
**So that** users gain phishing-resistant login with zero changes to `movie-ranking` v2 and background automations use rotatable least-privilege credentials.

## Acceptance Criteria

```gherkin
Scenario: Enroll and authenticate with a WebAuthn Passkey or TOTP MFA factor inside the Hosted Portal
  Given Elena enrolls a TOTP factor or WebAuthn Passkey on her account
  When Elena signs in at "auth.stephenmccray.com" and completes the second-factor or Passkey assertion
  Then the issued EdDSA token includes "amr" containing "otp" or "hwk"
  And invalid TOTP codes or WebAuthn assertions are rejected with 401 Unauthorized
```

```gherkin
Scenario: Issue and immediately revoke scoped M2M service account API keys
  Given Priya creates a service account for "movie-ranking-importer" with scope "movies:import"
  When Priya calls POST "/v1/service-accounts/{id}/api-keys"
  Then the response status is 201 returning the secret API key once
  And revoking the key via DELETE "/v1/service-accounts/{id}/api-keys/{key_id}" causes subsequent token exchanges with that key to return 401 Unauthorized
```

```gherkin
Scenario: Federate workspace login via an upstream enterprise OIDC identity provider
  Given a workspace configures an upstream OIDC provider at POST "/v1/workspaces/{workspace_id}/federation/oidc"
  When a user completes the upstream OIDC Authorization Code callback with a verified ID token
  Then the user is authenticated and mapped into the workspace membership cleanly
```

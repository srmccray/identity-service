---
id: '0002'
title: "EdDSA JWKS Discovery, OIDC S256 PKCE Exchange, and Rotating Refresh Session Families"
status: Accepted
created: 2026-12-17
persona: "Elena"
target_bc: "authn"
feature: "FEAT-AUTHN-01"
governing_prd: "PRD-0001"
scenarios:
  - "Publish edge-cacheable OIDC discovery metadata and Ed25519 JWKS public keys"
  - "Exchange OIDC authorization code with S256 PKCE verifier and reject mismatched verifiers"
  - "Rotate single-use refresh tokens and revoke entire session family on token replay"
---

# US-0002 — EdDSA JWKS Discovery, OIDC S256 PKCE Exchange, and Rotating Refresh Session Families

## Governing PRD
- [`PRD-0001: Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration`](../../product/accepted/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md)

## User Story

**As** Elena,
**I want** my sign-in sessions to issue short-lived `EdDSA`-signed access tokens backed by rotating refresh tokens and instant session revocation,
**So that** downstream apps like `movie-ranking` v2 verify my identity quickly while revoking stolen or logged-out sessions immediately.

## Acceptance Criteria

```gherkin
Scenario: Publish edge-cacheable OIDC discovery metadata and Ed25519 JWKS public keys
  Given an active Ed25519 signing key with a configured "kid"
  When a client requests GET "/.well-known/openid-configuration" and GET "/.well-known/jwks.json"
  Then both responses return status 200 with public Cache-Control headers
  And "/.well-known/jwks.json" contains the OKP Ed25519 public key matching the active "kid" without private key material
```

```gherkin
Scenario: Exchange OIDC authorization code with S256 PKCE verifier and reject mismatched verifiers
  Given a registered OIDC client "movie-ranking-web" and an authorization code issued for an S256 "code_challenge"
  When the client posts to "/oauth/token" with a mismatched "code_verifier"
  Then the response status is 400
  When the client posts a fresh authorization code to "/oauth/token" with the matching "code_verifier"
  Then the response status is 200 and returns an EdDSA "access_token", "id_token", and "refresh_token"
```

```gherkin
Scenario: Rotate single-use refresh tokens and revoke entire session family on token replay
  Given an active refresh session with refresh token "RT-1"
  When the client exchanges "RT-1" at POST "/oauth/token" with grant_type "refresh_token"
  Then the response status is 200 with a new refresh token "RT-2"
  When an attacker replays the consumed token "RT-1" at POST "/oauth/token"
  Then the response status is 401 and subsequent attempts to use "RT-2" also return 401
```

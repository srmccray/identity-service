Feature: OIDC PKCE Authorization, Rotating Refresh Sessions, and Edge-Cacheable JWKS

  Scenario: Publish edge-cacheable OIDC discovery metadata and Ed25519 JWKS public keys
    Given an active Ed25519 signing key with a configured "kid"
    When a client requests GET "/.well-known/openid-configuration" and GET "/.well-known/jwks.json"
    Then both responses return status 200 with public Cache-Control headers
    And "/.well-known/jwks.json" contains the OKP Ed25519 public key matching the active "kid" without private key material

  Scenario: Exchange OIDC authorization code with S256 PKCE verifier and reject mismatched verifiers
    Given a registered OIDC client "movie-ranking-web" and an authenticated user
    When an authorization code is issued for an S256 PKCE challenge
    Then exchanging the code with a mismatched code_verifier returns 400
    And exchanging a fresh code with the matching code_verifier returns 200 with EdDSA tokens

  Scenario: Rotate single-use refresh tokens and revoke entire session family on token replay
    Given an active OIDC refresh token RT-1
    When the client rotates RT-1 to RT-2 and an attacker replays RT-1
    Then replaying RT-1 returns 401 and subsequent use of RT-2 also returns 401

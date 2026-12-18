---
id: '0005'
title: Ed25519 (EdDSA) Signing Keyring, Edge-Cached JWKS, and OIDC Discovery Metadata
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0001
  - TASK-0002
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0006
  - ADR-0014
  - ADR-0015
governing_prds:
  - PRD-0001
governing_stories:
  - US-0002
target_bc: authn
---

# TASK-0005: Ed25519 (EdDSA) Signing Keyring, Edge-Cached JWKS, and OIDC Discovery Metadata

## Summary
Implement the asymmetric cryptographic core in `src/authn/`: `Ed25519` (`EdDSA`) keyring supporting an active signing `kid` plus overlapping retiring verification keys loaded from SSM/config (`PyJWT` + `cryptography`), `GET /.well-known/jwks.json` exporting RFC 8037 `OKP` public keys, and `GET /.well-known/openid-configuration` serving OIDC Discovery metadata with CloudFront-friendly `Cache-Control: public, max-age=300, stale-while-revalidate=3600` headers.

## Definition of Done (Blackbox Frontdoor TDD)
1. `GET /.well-known/jwks.json` publishes active and retiring `OKP`/`Ed25519` public keys (`kty`, `crv`, `x`, `kid`, `use`, `alg`) and never exposes private key parameters (`d`).
2. `GET /.well-known/openid-configuration` exposes compliant issuer, authorization, token, userinfo, and JWKS endpoints with edge `Cache-Control` headers.
3. Tokens minted with the active `kid` remain verifiable alongside tokens minted by retiring `kid`s during rotation windows.
4. Verified via `pytest-bdd` + Hypothesis key-rotation property tests (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Serve edge-cacheable OIDC discovery and multi-key Ed25519 JWKS
  Given an active Ed25519 key "kid-active" and a retiring key "kid-retiring"
  When a client fetches "/.well-known/jwks.json"
  Then HTTP 200 returns both public keys with Cache-Control headers and zero private key fields
```

## Hypothesis Invariant Properties
- `@given(...)`: Arbitrary claim sets signed under active/rotated `Ed25519` keyrings always round-trip cleanly under matching `kid`/`aud`/`iss` and fail closed under mutated signatures, wrong `aud`, or unknown `kid`.

## Mutation Testing Scope
- `src/authn/domain/` keyring rotation, JWT claim builder, and JWKS serializer (`>=80%` mutant kill target).

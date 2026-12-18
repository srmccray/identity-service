---
id: '0013'
title: WebAuthn Passkeys and TOTP MFA Step-Up in Hosted Portal
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0006
  - TASK-0008
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0006
  - ADR-0013
  - ADR-0015
governing_prds:
  - PRD-0002
governing_stories:
  - US-0009
target_bc: authn
---

# TASK-0013: WebAuthn Passkeys and TOTP MFA Step-Up in Hosted Portal

## Summary
Add phishing-resistant FIDO2/WebAuthn Passkeys (`/v1/auth/passkeys/register/*`, `/authenticate/*`) and RFC 6238 TOTP MFA + single-use recovery codes (`/v1/auth/mfa/totp/*`) to `src/authn/` and `portal/`, propagating `amr` (`pwd`, `otp`, `hwk`) claims into issued OIDC tokens so `movie-ranking` v2 and all connected apps inherit Passkey and MFA login with zero downstream code changes.

## Definition of Done (Blackbox Frontdoor TDD)
1. WebAuthn registration and assertion ceremonies store Postgres-backed challenges, verify origin/RP ID (`auth.stephenmccray.com`) and signature counters, and allow passwordless or second-factor sign-in.
2. TOTP MFA enrollment issues recovery codes once, enforces step-up verification prior to minting full-assurance tokens, and prevents TOTP code replay within the same time step.
3. Hosted Portal UI renders Passkey & MFA enrollment/challenge views seamlessly during OIDC login.
4. Verified via `pytest-bdd` scenarios for `US-0009` and Hypothesis TOTP/counter replay tests (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Complete Passkey or TOTP step-up in Hosted Portal and emit amr claims
  Given a user with an enrolled TOTP factor or WebAuthn Passkey
  When the user completes the challenge on auth.stephenmccray.com
  Then the minted EdDSA token includes "amr" reflecting the verified factor and rejects replayed or invalid assertions with 401
```

## Hypothesis Invariant Properties
- `@given(...)`: Non-monotonic WebAuthn `sign_count` regressions and replayed TOTP time-step digests are strictly rejected.

## Mutation Testing Scope
- `src/authn/` TOTP window/replay validator and WebAuthn challenge/counter state machine (`>=80%` mutant kill target).

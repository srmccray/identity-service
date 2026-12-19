---
id: '0013'
title: RFC 6238 TOTP MFA Backend, Recovery Codes, and amr Propagation
status: Complete
dependencies:
- TASK-0006
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0013
- ADR-0014
- ADR-0015
governing_prds:
- PRD-0002
governing_stories:
- US-0009
target_bc: authn
---

# TASK-0013: RFC 6238 TOTP MFA Backend, Recovery Codes, and amr Propagation

## Summary
Implement zero-dependency (Python stdlib `hmac`/`hashlib`/`struct`/`base64`) RFC 6238 TOTP MFA in `src/authn/` with Alembic migration `0007_authn_mfa_and_passkeys` (<= 32 chars): enrollment (`/v1/auth/mfa/totp/enroll`, `/confirm`), verification challenge (`/v1/auth/mfa/totp/verify`), single-use hashed recovery codes, Postgres-backed time-step replay prevention, factor disable/status endpoints, and `amr` (`pwd`, `otp`) claim propagation on issued `EdDSA` tokens.

## Definition of Done (Blackbox Frontdoor TDD)
1. Alembic revision `0007_authn_mfa_and_passkeys` (`<= 32` chars) creates TOTP, recovery code, and WebAuthn credential/challenge tables cleanly on SQLite and PostgreSQL 16.
2. Enrollment returns the base32 secret and `otpauth://` URI once plus single-use recovery codes shown once (stored only as hashes).
3. Verifying a valid TOTP code succeeds and mints/upgrades tokens containing `amr` with `"otp"`; replaying the same code in the same time step or supplying an invalid code returns `401 Unauthorized`.
4. Consuming a recovery code works strictly once and rejects reuse with `401 Unauthorized`.
5. Verified via `pytest-bdd` scenarios for `US-0009` and Hypothesis RFC 6238 window/replay tests (`<400` lines target per file).

## Acceptance Criteria

```gherkin
Scenario: Enroll and verify a TOTP MFA factor with replay protection and amr propagation
  Given Elena enrolls and confirms a TOTP factor on her account
  When Elena signs in and completes the TOTP challenge with a valid code
  Then the issued EdDSA token includes "amr" containing "otp"
  And replaying the same TOTP code or submitting an invalid code returns 401 Unauthorized
```

## Hypothesis Invariant Properties
- `@given(...)`: RFC 6238 code generation is deterministic for `(secret, time_step)`, accepts only within the configured skew window, and strictly rejects any previously accepted time-step digest.

## Mutation Testing Scope
- `src/authn/totp.py` RFC 6238 verifier, replay guard, and recovery-code consumer (`>=80%` mutant kill target under `mutmut`).

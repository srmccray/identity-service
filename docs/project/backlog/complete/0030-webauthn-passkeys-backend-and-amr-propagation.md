---
id: '0030'
title: WebAuthn Passkeys Backend and amr Propagation
status: Complete
dependencies:
- TASK-0013
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0011
- ADR-0013
- ADR-0015
governing_prds:
- PRD-0002
governing_stories:
- US-0009
target_bc: authn
---

# TASK-0030: WebAuthn Passkeys Backend and amr Propagation

## Summary
Implement FIDO2/WebAuthn Passkeys registration and passwordless/step-up assertion ceremonies in `src/authn/` using the tables introduced in `0007_authn_mfa_and_passkeys`: `/v1/auth/passkeys/register/options`, `/register/verify`, `/authenticate/options`, `/authenticate/verify`, and passkey list/delete endpoints. Store challenges in PostgreSQL, verify origin and RP ID (`auth.stephenmccray.com`), enforce monotonic `sign_count` regression checks, and emit `amr` (`hwk`) claims in `EdDSA` tokens.

> **Approved Dependency Addition (ADR-0011)**: User approved adding a WebAuthn library (e.g., `webauthn` / `py_webauthn`) to `pyproject.toml` and updating `uv.lock` cleanly; verify the packaged ARM64 Lambda zip stays within the `35 MB` budget enforced by `scripts/lambda_smoke.py`.

## Definition of Done (Blackbox Frontdoor TDD)
1. Registration and authentication challenges are persisted in PostgreSQL with short TTLs and consumed strictly once.
2. Attestation and assertion verification enforce exact RP ID and origin matching, rejecting mismatched origins or expired/replayed challenges with `401 Unauthorized`.
3. Non-monotonic `sign_count` regressions (when prior count > 0) are rejected as cloned credentials (`401 Unauthorized`) and logged to the hash-chained audit trail.
4. Valid assertions mint `EdDSA` tokens containing `"amr": ["hwk"]` (or combined with `"pwd"` on step-up).
5. Verified via `pytest-bdd` scenarios for `US-0009`, Hypothesis `sign_count`/challenge replay invariants, and `scripts/package_lambda.sh` zip size compliance (`<400` lines target per file).

## Acceptance Criteria

```gherkin
Scenario: Register and authenticate with a WebAuthn Passkey emitting amr hwk claims
  Given Elena registers a WebAuthn Passkey bound to "auth.stephenmccray.com"
  When Elena completes an authentication assertion with a valid signature and advancing sign_count
  Then the issued EdDSA token includes "amr" containing "hwk"
  And a regressed sign_count or invalid assertion returns 401 Unauthorized
```

## Hypothesis Invariant Properties
- `@given(...)`: Non-monotonic `sign_count` regressions (when `stored_count > 0` and `new_count <= stored_count`) and replayed challenge nonces are strictly rejected across randomized counter sequences.

## Mutation Testing Scope
- `src/authn/passkeys.py` challenge lifecycle and `sign_count` guard (`>=80%` mutant kill target under `mutmut`).

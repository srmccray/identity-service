---
id: '0031'
title: Hosted Portal TOTP and Passkey Enrollment and Step-Up UI
status: Complete
dependencies:
- TASK-0013
- TASK-0030
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0013
governing_prds:
- PRD-0002
governing_stories:
- US-0009
target_bc: portal
---

# TASK-0031: Hosted Portal TOTP and Passkey Enrollment and Step-Up UI

## Summary
Add TOTP MFA and WebAuthn Passkey user interfaces to the Hosted Portal (`portal/assets/views/mfa.js`, plus login step-up challenge in `login.js` and security controls in `account.js`) so users enroll TOTP with one-time recovery codes, register/manage Passkeys via `navigator.credentials`, and complete MFA or passwordless Passkey sign-in during OIDC authorization—with zero changes required in `movie-ranking` v2.

## Definition of Done (Blackbox Frontdoor TDD)
1. `/account` security section supports enrolling/confirming/disabling TOTP (displaying base32 secret, `otpauth://` URI, and one-time recovery codes cleanly) and registering/removing named Passkeys.
2. `/login` supports passwordless Passkey sign-in (gracefully hidden when `window.PublicKeyCredential` is unavailable) and redirects into the TOTP/recovery-code step-up challenge when required before resuming OIDC PKCE flow.
3. Zero `localStorage`/`sessionStorage` token storage and full XSS-safe rendering across all new views.
4. Verified via Node tests in `portal/tests/` covering MFA step-up, recovery code rendering, and base64url WebAuthn helper conversions (`<400` lines target per file).

## Acceptance Criteria

```gherkin
Scenario: Complete TOTP step-up or Passkey sign-in inside the Hosted Portal during OIDC login
  Given Elena has an enrolled TOTP factor or WebAuthn Passkey
  When Elena navigates through the Hosted Portal login flow and completes the factor challenge
  Then the portal resumes the OIDC authorize redirect cleanly with no client-side token persistence
```

## Hypothesis Invariant Properties
- Base64url encode/decode helper round-trips verified across randomized byte arrays in `portal/tests/`.

## Mutation Testing Scope
- JavaScript Portal views verified via `node --test portal/tests/portal.test.mjs`; excluded from Python `mutmut` scope.

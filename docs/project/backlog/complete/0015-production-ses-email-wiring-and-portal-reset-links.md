---
id: '0015'
title: Production SES Email Wiring and Portal Reset Links
status: Complete
dependencies:
- TASK-0004
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0009
- ADR-0015
governing_prds:
- PRD-0003
governing_stories:
- US-0010
target_bc: identity
---

# TASK-0015: Production SES Email Wiring and Portal Reset Links

## Summary
Wire `SES_SOURCE_EMAIL` and `AWS_REGION` into `Settings`, automatically select `SESEmailSender` inside `create_app()` when `ses_source_email` is configured (falling back to `InMemoryEmailSender` for tests/local dev), and include a properly URL-encoded `{issuer}/reset-password?token=...` link in outbound reset notifications.

## Definition of Done (Blackbox Frontdoor TDD)
1. `create_app()` instantiates `SESEmailSender` when `ses_source_email` is non-empty and `InMemoryEmailSender` when empty.
2. `build_password_reset_link` and `build_password_reset_message` handle trailing slashes and special characters cleanly.
3. Frontdoor tests, Hypothesis property tests (`@given`), and `pytest-bdd` scenarios for `US-0010` pass cleanly (`<400` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Select SESEmailSender automatically when SES_SOURCE_EMAIL is configured and default to InMemoryEmailSender locally
  Given Settings with an empty "ses_source_email" versus a configured "ses_source_email"
  When "create_app" initializes the identity service without an explicit "email_sender" override
  Then the default local configuration uses "InMemoryEmailSender" and the configured configuration uses "SESEmailSender"
```

## Hypothesis Invariant Properties
- `@given(...)`: Any valid issuer origin and arbitrary URL-safe reset token round-trips through `build_password_reset_link` and `urllib.parse.parse_qs` without double slashes or parameter corruption.

## Mutation Testing Scope
- `src/identity/email_port.py` link builder and message formatting logic (`>=80%` mutant kill target).

---
id: '0010'
title: "Production SES Password Reset Email Delivery and Clickable Portal Links"
status: Accepted
created: 2026-12-18
persona: "Elena"
target_bc: "identity"
feature: "FEAT-IDENTITY-02"
governing_prd: "PRD-0003"
scenarios:
  - "Select SESEmailSender automatically when SES_SOURCE_EMAIL is configured and default to InMemoryEmailSender locally"
  - "Format password reset emails with a clickable Hosted Portal reset link using the configured issuer"
---

# US-0010 — Production SES Password Reset Email Delivery and Clickable Portal Links

## Governing PRD
- [`PRD-0003: Production Go-Live on auth.stephenmccray.com & Automated CI/CD Pipeline`](../../product/accepted/prd-0003-auth-domain-go-live-and-cicd.md)

## User Story

**As** Elena (a user of `auth.stephenmccray.com`),
**I want** password reset emails delivered via AWS SES in production with a clickable link directly to the Hosted Portal reset screen,
**So that** I can reset my password seamlessly without manually copying raw tokens out of plain text or losing emails to an in-memory dev stub.

## Acceptance Criteria

```gherkin
Scenario: Select SESEmailSender automatically when SES_SOURCE_EMAIL is configured and default to InMemoryEmailSender locally
  Given Settings with an empty "ses_source_email" versus a configured "ses_source_email"
  When "create_app" initializes the identity service without an explicit "email_sender" override
  Then the default local configuration uses "InMemoryEmailSender" and the configured configuration uses "SESEmailSender"

Scenario: Format password reset emails with a clickable Hosted Portal reset link using the configured issuer
  Given an issuer URL "https://auth.stephenmccray.com/" and a password reset token
  When the password reset message formatter constructs the outbound email body
  Then the message body contains a properly URL-encoded "https://auth.stephenmccray.com/reset-password?token=..." link alongside the expiry notice
```

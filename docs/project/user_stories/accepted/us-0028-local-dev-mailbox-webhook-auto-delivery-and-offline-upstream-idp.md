---
id: '0028'
title: "Local Dev Mailbox, Webhook Auto-Delivery and Offline Upstream IdP"
status: Accepted
created: 2026-12-20
persona: "Theo"
target_bc: "devkit"
feature: "FEAT-DEVX-03"
governing_prd: "PRD-0009"
scenarios:
  - "Password reset email is visible in the dev mailbox"
  - "Lifecycle webhook reaches a localhost receiver automatically"
  - "Google sign-in works offline against the mock upstream IdP"
---

# US-0028 — Local Dev Mailbox, Webhook Auto-Delivery and Offline Upstream IdP

## Governing PRD
- [`PRD-0009: Local Developer Experience & Integration Sandbox`](../../product/accepted/prd-0009-local-developer-experience-and-integration-sandbox.md)

## User Story

As **Nina** and **Theo** (testing emails, lifecycle webhooks, and social login locally),
**I want** a visible mailbox, automatic webhook delivery to localhost, and a mock upstream IdP,
**So that** I can verify the complete user journeys offline with no SES, Google credentials, or manual dispatch.

## Acceptance Criteria

```gherkin
Scenario: Password reset email is visible in the dev mailbox
  Given a local sandbox without SES configured
  When a user requests a password reset through the public API
  Then "dev.py mail --latest" prints a reset link that completes the reset

Scenario: Lifecycle webhook reaches a localhost receiver automatically
  Given a webhook subscription to a localhost echo receiver
  When a user profile is updated
  Then the receiver gets a "user.updated" delivery with a valid HMAC signature without manual dispatch

Scenario: Google sign-in works offline against the mock upstream IdP
  Given upstream IdP endpoints pointed at "/_dev/upstream-idp"
  When a user starts Google sign-in
  Then the callback links or creates the account and issues a session
```

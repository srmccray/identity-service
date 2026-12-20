---
id: '0030'
title: "Production Safety Guard for Developer Features"
status: Accepted
created: 2026-12-20
persona: "Devon"
target_bc: "core"
feature: "FEAT-DEVX-05"
governing_prd: "PRD-0009"
scenarios:
  - "Dev routes are absent in production, container image, and exported OpenAPI"
  - "Local profile refuses to boot on Lambda or with SSM prefix configured"
  - "Developer features are gated for every non-local profile"
---

# US-0030 — Production Safety Guard for Developer Features

## Governing PRD
- [`PRD-0009: Local Developer Experience & Integration Sandbox`](../../product/accepted/prd-0009-local-developer-experience-and-integration-sandbox.md)

## User Story

As **Devon** (accountable for the production identity provider),
**I want** every developer convenience to be structurally unreachable unless the app is explicitly in the local profile,
**So that** dev impersonation, token minting, and file mailboxes can never be exposed on auth.stephenmccray.com.

## Acceptance Criteria

```gherkin
Scenario: Dev routes are absent in production, container image, and exported OpenAPI
  Given the app created with app_env "production" or via offline OpenAPI export
  When any "/_dev/*" path is requested or the OpenAPI schema is inspected
  Then the response is 404 and the OpenAPI schema lists no dev routes

Scenario: Local profile refuses to boot on Lambda or with SSM prefix configured
  Given app_env "local" with AWS_LAMBDA_FUNCTION_NAME, AWS_EXECUTION_ENV, or a non-empty ssm_parameter_prefix
  When the app starts
  Then startup fails with a clear configuration error before serving any request

Scenario: Developer features are gated for every non-local profile
  Given any generated settings where app_env is not "local"
  When the feature policy is evaluated
  Then dev routes, file mailbox, impersonation, and mock IdP are all disabled
```

---
id: '0020'
title: "Proactive Refactoring, Synthetic Canary, and Small-PR Governance"
status: Accepted
created: 2026-12-19
persona: "Devon"
target_bc: "core"
feature: "FEAT-OPS-02"
governing_prd: "PRD-0006"
scenarios:
  - "Decompose near-limit modules below 320 lines with zero behavioral regressions"
  - "Monitor live production endpoints continuously via a scheduled synthetic canary workflow"
  - "Codify small-PR isolated-infra cutover rules in AGENTS.md and Diataxis documentation with BDD coverage"
---

# US-0020 — Proactive Refactoring, Synthetic Canary, and Small-PR Governance

## Governing PRD
- [`PRD-0006: Autonomous Delivery Hardening, AWS Preflight & Quality Gates`](../../product/accepted/prd-0006-autonomous-delivery-hardening-and-aws-preflight.md)

## User Story

**As** Devon (keeping the codebase readable and production observable across autonomous runs),
**I want** core modules approaching 400 lines proactively decomposed, a scheduled synthetic canary verifying live production health between deploys, and explicit small-PR / isolated-infra cutover rules documented in `AGENTS.md` and Diataxis docs,
**So that** future autonomous changes remain small, safe, easy to review, and quickly diagnosed if an external dependency drifts.

## Acceptance Criteria

```gherkin
Scenario: Decompose near-limit modules below 320 lines with zero behavioral regressions
  Given "src/authn/oidc_service.py", "src/authn/session_service.py", "src/authn/google_service.py", and "infra/lib/identity-service-stack.ts"
  When each module is refactored into focused single-responsibility helpers
  Then every file stays comfortably below 320 lines and all pytest, Node, and CDK tests continue passing cleanly

Scenario: Monitor live production endpoints continuously via a scheduled synthetic canary workflow
  Given ".github/workflows/canary.yml"
  When the scheduled cron or manual workflow_dispatch runs
  Then it invokes "scripts/smoke_check.py" against "https://auth.stephenmccray.com" verifying "/healthz?check_db=true", JWKS, OIDC discovery, and Portal "/"

Scenario: Codify small-PR isolated-infra cutover rules in AGENTS.md and Diataxis documentation with BDD coverage
  Given "AGENTS.md", Diataxis docs under "docs/", and "pytest-bdd" scenarios for Milestone 3b
  When governance rules and acceptance tests are inspected and executed
  Then isolated infra cutovers and small single-track PR guidance are documented
  And all Milestone 3b BDD scenarios pass cleanly
```

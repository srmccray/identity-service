---
id: '0014'
title: "SpecOps Portfolio Hygiene and Access-Policy Traceability"
status: Accepted
created: 2026-12-18
persona: "Devon"
target_bc: "core"
feature: "FEAT-CORE-02"
governing_prd: "PRD-0004"
scenarios:
  - "Enforce REGISTRY.md completeness and zero broken relative Markdown links under docs/project/ in CI"
  - "Maintain BDD traceability for access-policy controls and complete Diataxis guardrail documentation"
---

# US-0014 — SpecOps Portfolio Hygiene and Access-Policy Traceability

## Governing PRD
- [`PRD-0004: Pre-Deploy Guardrails, Artifact & Migration Verification, and Release Hygiene`](../../product/shipped/prd-0004-pre-deploy-guardrails-and-release-reliability.md)

## User Story

**As** Devon (maintaining specifications as code),
**I want** automated CI checks for `REGISTRY.md` completeness and relative Markdown link integrity, repaired `PRD-0001` references, backfilled BDD traceability for access-policy controls, and updated Diataxis docs for hooks and rollback,
**So that** SpecOps documentation stays accurate, navigable, and synchronized with deployed code.

## Acceptance Criteria

```gherkin
Scenario: Enforce REGISTRY.md completeness and zero broken relative Markdown links under docs/project/ in CI
  Given the standalone invariant checker in "scripts/ci_invariants.py" and project docs under "docs/project/"
  When CI executes registry completeness and link integrity checks across ADRs, PRDs, user stories, and backlog tasks
  Then missing registry entries and broken relative Markdown links (including stale "product/accepted/prd-0001" links) fail with non-zero exit status
  And the repository passes with zero missing registry rows and zero broken links once repaired

Scenario: Maintain BDD traceability for access-policy controls and complete Diataxis guardrail documentation
  Given the implemented "ALLOW_PASSWORD_AUTH" and "ALLOWED_EMAILS" controls and Milestone 1c guardrail tooling
  When documentation audits and "uv run spec-ops docs build" execute
  Then access-policy behavior is linked to accepted SpecOps BDD specifications and tests
  And "docs/how-to/infra/index.md" and "docs/reference/infra/index.md" document hooks, CI gates, branch protection, and rollback procedures cleanly
```

## Linked Tests & Access-Policy Traceability
- **Access-Policy BDD & Frontdoor Tests (`ALLOW_PASSWORD_AUTH`, `ALLOWED_EMAILS`, commit `46582f8`)**: `tests/access_policy.feature`, `tests/test_bdd_access_policy.py`, `tests/test_access_policy_frontdoor.py`, `tests/test_access_policy_properties.py`
- **Guardrails BDD & Invariant Tests**: `tests/pre_deploy_guardrails.feature`, `tests/test_bdd_pre_deploy_guardrails.py`, `tests/test_ci_invariants.py`

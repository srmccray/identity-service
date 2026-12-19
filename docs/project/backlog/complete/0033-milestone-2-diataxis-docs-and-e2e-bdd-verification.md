---
id: '0033'
title: Milestone 2 Diataxis Docs and End-to-End PRD-0002 BDD Verification
status: Complete
created: 2026-12-18
dependencies:
- TASK-0029
- TASK-0031
- TASK-0032
governing_adrs:
- ADR-0001
- ADR-0002
- ADR-0006
- ADR-0016
governing_prds:
- PRD-0002
governing_stories:
- US-0007
- US-0008
- US-0009
target_bc: core
---

# TASK-0033: Milestone 2 Diataxis Docs and End-to-End PRD-0002 BDD Verification

## Summary
Close Milestone 2 (`PRD-0002`) by updating Diataxis tutorials, how-to guides, reference specs, and architecture explanations across `tenants`, `authz`, `authn`, `portal`, and `sdk`, reconciling any stale draft placeholders, and verifying complete end-to-end `pytest-bdd` coverage across `US-0007`, `US-0008`, and `US-0009` alongside clean `spec-ops docs build` and `ci_invariants.py` checks.

## Definition of Done (Blackbox Frontdoor TDD)
1. End-to-end `pytest-bdd` scenarios verify every checkable outcome in `PRD-0002` across `US-0007`–`US-0009`.
2. Diataxis docs under `docs/{tutorials,how-to,reference,explanation}/{tenants,authz,authn,portal,sdk}/` reflect implemented APIs, Portal workspace switcher & MFA/Passkey flows, M2M keys, and `identity-client` `require_permission`.
3. `uv run spec-ops docs build`, `uv run spec-ops health --security`, and `scripts/ci_invariants.py --file-limits --numbering --registries --links` all exit `0`.

## Acceptance Criteria

```gherkin
Scenario: Ship Milestone 2 documentation and end-to-end PRD-0002 acceptance coverage
  Given all Milestone 2 vertical slices TASK-0011 through TASK-0032 are complete
  When end-to-end BDD verification, invariant checks, and "uv run spec-ops docs build" execute
  Then all US-0007, US-0008, and US-0009 scenarios pass and docs compile with zero broken links
```

## Hypothesis Invariant Properties
- Existing per-BC property suites pass cleanly; link/registry integrity enforced via `scripts/ci_invariants.py`.

## Mutation Testing Scope
- Integration and documentation capstone; per-BC domain modules verified within their respective tasks (`TASK-0011`–`TASK-0032`).

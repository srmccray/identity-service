---
id: '0025'
title: "Acyclic DDD Composition Root and Zero Danger-Zone Modularity"
status: Accepted
created: 2026-12-19
persona: "Devon"
target_bc: "core"
feature: "FEAT-ARCH-01"
governing_prd: "PRD-0008"
scenarios:
  - "Extracting the FastAPI composition root into src/composition eliminates all core bounded-context cycles"
  - "Decomposing Danger Zone files brings modularity debt to zero watch-zone warnings"
---

# US-0025 — Acyclic DDD Composition Root and Zero Danger-Zone Modularity

## Governing PRD
- [`PRD-0008: Operational Wiring Verification, Acyclic DDD Composition Root & Modularity Hygiene`](../../product/accepted/prd-0008-operational-wiring-clean-architecture-and-modularity.md)

## User Story

**As** Devon (maintaining clean DDD boundaries and readable modules across autonomous runs),
**I want** the FastAPI composition root extracted out of `src/core/` into `src/composition/` and the 4 files in the modularity Danger Zone decomposed below 320 lines,
**So that** `spec-ops health --architecture` reports zero dependency cycles and every source and test module stays well clear of the 400-line warning threshold.

## Acceptance Criteria

```gherkin
Scenario: Extracting the FastAPI composition root into src/composition eliminates all core bounded-context cycles
  Given "src/composition/app.py", "src/composition/milestone2_wiring.py", and "src/composition/openapi_export.py"
  When "uv run spec-ops health --architecture" executes across the repository
  Then zero cyclic dependencies and zero forbidden cross-context imports are reported
  And Lambda, OpenAPI export, docs build, and all pytest suites pass cleanly

Scenario: Decomposing Danger Zone files brings modularity debt to zero watch-zone warnings
  Given "src/tenants/service.py", "src/authn/federation.py", "tests/test_core_foundation.py", and "packages/identity-client/tests/test_sdk_frontdoor.py"
  When each file is decomposed into focused cohesive modules
  Then every refactored file and new helper stays strictly below 320 lines
  And "uv run spec-ops health --modularity" reports zero Danger Zone files
```

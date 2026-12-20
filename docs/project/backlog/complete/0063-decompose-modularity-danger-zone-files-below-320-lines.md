---
id: '0063'
title: Decompose Modularity Danger-Zone Files Below 320 Lines
status: Complete
dependencies:
- TASK-0050
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0021
governing_prds:
- PRD-0008
governing_stories:
- US-0025
target_bc: tenants
---

# TASK-0063: Decompose Modularity Danger-Zone Files Below 320 Lines

## Summary
Clear all 4 Danger Zone warnings flagged by `uv run spec-ops health --modularity` with zero behavioral changes:
1. Split `src/tenants/service.py` (367 lines) by extracting invitation helpers into `src/tenants/invitations.py` (target both `<320` lines).
2. Split `src/authn/federation.py` (351 lines) by extracting upstream OIDC token/discovery helpers into `src/authn/federation_helpers.py` (target both `<320` lines).
3. Split `tests/test_core_foundation.py` (358 lines) into cohesive files (`test_core_foundation.py` + `test_core_config_errors.py`, both `<320` lines).
4. Split `packages/identity-client/tests/test_sdk_frontdoor.py` (356 lines) into `test_sdk_frontdoor.py` + `test_sdk_webhooks.py` (both `<320` lines).

## Definition of Done (Blackbox Frontdoor TDD)
1. All 4 original files and all extracted helper/test files are strictly `<320` lines.
2. `uv run spec-ops health --modularity` reports **0 Danger Zone files**.
3. `uv run pytest`, `uv run ruff check`, and `uv run mypy` pass 100% cleanly with preserved public imports.

## Acceptance Criteria

```gherkin
Scenario: Decomposing Danger Zone files brings modularity debt to zero watch-zone warnings
  Given "src/tenants/service.py", "src/authn/federation.py", "tests/test_core_foundation.py", and "packages/identity-client/tests/test_sdk_frontdoor.py"
  When each file is decomposed into focused cohesive modules
  Then every refactored file and new helper stays strictly below 320 lines
  And "uv run spec-ops health --modularity" reports zero Danger Zone files
```

## Hypothesis Invariant Properties
- Existing `tests/test_tenants_properties.py` and `tests/test_m2m_federation_properties.py` continue passing unchanged.

## Mutation Testing Scope
- Pure refactor preserving public API contracts; existing domain mutation scopes remain unchanged.

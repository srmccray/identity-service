---
id: '0026'
title: Access-Policy Spec Traceability and Guardrails Diataxis Documentation
status: Complete
dependencies:
- TASK-0023
- TASK-0024
- TASK-0025
governing_adrs:
- ADR-0001
- ADR-0002
- ADR-0006
- ADR-0017
governing_prds:
- PRD-0004
governing_stories:
- US-0014
target_bc: core
---

# TASK-0026: Access-Policy Spec Traceability and Guardrails Diataxis Documentation

## Summary
Close the remaining SpecOps traceability and Diataxis documentation gaps from Milestone 1c:
1. Backfill an accepted SpecOps story/task reference (and Gherkin acceptance coverage linked to `tests/test_access_policy_frontdoor.py` / `tests/test_access_policy_properties.py`) for the `ALLOW_PASSWORD_AUTH` and `ALLOWED_EMAILS` controls introduced in commit `46582f8`.
2. Update `docs/how-to/infra/index.md` and `docs/reference/infra/index.md` with step-by-step instructions for installing local hooks (`scripts/install_hooks.sh`), running pre-deploy checks locally, verifying/enforcing `main` branch protection (`scripts/verify_branch_protection.py`), inspecting smoke check output, and performing manual/automated Lambda `live` alias rollbacks.
3. Also reconcile `deploy-pages.yml` skip transparency (explicit warning/summary annotation or fallback) and verify `uv run spec-ops docs build` succeeds cleanly.

## Definition of Done (Blackbox Frontdoor TDD)
1. `ALLOW_PASSWORD_AUTH` and `ALLOWED_EMAILS` controls are documented in SpecOps artifacts with linked tests and zero orphaned capabilities.
2. `docs/how-to/infra/index.md` and `docs/reference/infra/index.md` accurately document all Milestone 1c hooks, CI gates, branch protection, smoke checks, and rollback runbooks.
3. `uv run spec-ops docs build` exits cleanly with zero broken links, and `scripts/ci_invariants.py --registries --links` passes (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Maintain BDD traceability for access-policy controls and complete Diataxis guardrail documentation
  Given the implemented "ALLOW_PASSWORD_AUTH" and "ALLOWED_EMAILS" controls and Milestone 1c guardrail tooling
  When documentation audits and "uv run spec-ops docs build" execute
  Then access-policy behavior is linked to accepted SpecOps BDD specifications and tests
  And "docs/how-to/infra/index.md" and "docs/reference/infra/index.md" document hooks, CI gates, branch protection, and rollback procedures cleanly
```

## Hypothesis Invariant Properties
- Existing `tests/test_access_policy_properties.py` covers access-policy invariants; documentation link/registry checks enforced via `scripts/ci_invariants.py`.

## Mutation Testing Scope
- Documentation and traceability task; excluded from Python `mutmut` scope (`src/core/access_policy.py` covered by existing property/frontdoor tests).

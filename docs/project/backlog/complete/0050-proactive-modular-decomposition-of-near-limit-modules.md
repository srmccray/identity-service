---
id: '0050'
title: Proactive Modular Decomposition of Near-Limit Modules
status: Complete
dependencies:
- TASK-0036
- TASK-0034
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0019
governing_prds:
- PRD-0006
governing_stories:
- US-0020
target_bc: core
---

# TASK-0050: Proactive Modular Decomposition of Near-Limit Modules

## Summary
Proactively refactor the four modules approaching the 400-line ADR-0002 warning threshold before future feature growth trips warnings:
- `src/authn/oidc_service.py` (`398` lines) → extract client registry CRUD & validation into `src/authn/oidc_clients.py`.
- `src/authn/session_service.py` (`388` lines) → extract refresh-family rotation/token helpers into `src/authn/session_tokens.py`.
- `src/authn/google_service.py` (`387` lines) → extract upstream HTTP/token verification helpers into `src/authn/google_client.py`.
- `infra/lib/identity-service-stack.ts` (`370` lines) → extract CloudFront/API Gateway wiring into `infra/lib/edge-routing.ts`.

Preserve 100% public API compatibility and zero behavioral changes.

## Definition of Done (Blackbox Frontdoor TDD)
1. Each of the four original files and all newly extracted helper modules stays strictly `<320` lines.
2. Public imports, method signatures, and CDK stack resource IDs/outputs remain backward-compatible.
3. Full `pytest`, `node --test`, `tsc --noEmit`, `cdk-template.test.ts`, offline `cdk synth`, `ruff`, and `mypy` pass with zero regressions.

## Acceptance Criteria

```gherkin
Scenario: Decompose near-limit modules below 320 lines with zero behavioral regressions
  Given "src/authn/oidc_service.py", "src/authn/session_service.py", "src/authn/google_service.py", and "infra/lib/identity-service-stack.ts"
  When each module is refactored into focused single-responsibility helpers
  Then every file stays comfortably below 320 lines and all pytest, Node, and CDK tests continue passing cleanly
```

## Hypothesis Invariant Properties
- Existing Hypothesis property tests across `authn` and `infra` pass without modification.

## Mutation Testing Scope
- Existing domain/service mutation targets remain intact; pure structural decomposition verified via full blackbox suite.

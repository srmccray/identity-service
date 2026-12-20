---
id: '0070'
title: Local Webhook Auto-Dispatch, Tail and Echo Receiver
status: Complete
dependencies:
- TASK-0065
- TASK-0067
governing_adrs:
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0009
- ADR-0022
governing_prds:
- PRD-0009
governing_stories:
- US-0028
target_bc: devkit
---

# TASK-0070: Local Webhook Auto-Dispatch, Tail and Echo Receiver

## Summary
Add a local-only asyncio loop invoking `AuditOutboxService.dispatch_pending` on an interval, `dev.py webhooks tail`, and an optional built-in echo receiver that verifies signatures with `identity-client`.

## Definition of Done (Blackbox Frontdoor TDD)
1. A `user.updated` event reaches a localhost receiver with a valid signature without manual dispatch.
2. The loop is never started outside local.
3. `uv run spec-ops health`, `uv run pytest`, and `uv lock --check` pass; every file stays below 400 lines.

## Acceptance Criteria

```gherkin
Scenario: Webhook auto-delivery
  Given a subscription to a localhost echo receiver
  When a user profile is updated
  Then the receiver gets a signed user.updated delivery
```

## Hypothesis Invariant Properties
- Dispatch is at-least-once and never delivers an unsigned payload.

## Mutation Testing Scope
- Dispatch loop scheduling helper (>= 80% mutant kill).

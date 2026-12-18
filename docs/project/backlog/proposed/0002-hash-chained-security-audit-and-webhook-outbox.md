---
id: '0002'
title: Hash-Chained Security Audit Store and Transactional Webhook Outbox
status: Proposed
created: 2026-12-17
dependencies:
  - TASK-0001
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0007
  - ADR-0015
  - ADR-0016
governing_prds:
  - PRD-0001
governing_stories:
  - US-0006
target_bc: audit
---

# TASK-0002: Hash-Chained Security Audit Store and Transactional Webhook Outbox

## Summary
Implement the `src/audit/` bounded context: pure hash-chained `AuditEvent` domain model (`prev_hash` + `SHA-256` canonical digest), append-only PostgreSQL persistence, `/v1/audit-events` query & `/v1/audit-events/verify` chain-integrity frontdoors, and a Postgres transactional webhook outbox with `HMAC-SHA256` signing (`X-Identity-Signature`, timestamp replay protection) safe for ephemeral AWS Lambda execution.

## Definition of Done (Blackbox Frontdoor TDD)
1. Appending security events computes a deterministic SHA-256 chain across predecessors; `GET /v1/audit-events/verify` detects any altered record.
2. Transactional outbox commits lifecycle webhook events (`user.deleted`, `user.updated`) atomically in the caller's DB transaction and signs deliveries with `t=<unix>,v1=<hmac_sha256>`.
3. Verified via frontdoor HTTP tests, `pytest-bdd` scenarios, and Hypothesis tamper-detection property tests (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Verify intact hash chain and sign transactional outbox webhook deliveries
  Given multiple security audit events appended through public frontdoors
  When an operator calls GET "/v1/audit-events/verify"
  Then the response status is 200 with {"valid": true}
  And dispatching queued outbox events produces valid HMAC-SHA256 signatures
```

## Hypothesis Invariant Properties
- `@given(...)`: Any single-byte mutation, deletion, or reordering across an arbitrary sequence of `AuditEvent` records is deterministically flagged invalid by chain verification.

## Mutation Testing Scope
- `src/audit/domain/` hash-chain computation and webhook HMAC signing logic (`>=80%` mutant kill target).
